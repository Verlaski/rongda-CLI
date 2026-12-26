"""Project discovery shared by the CLI and MCP."""
from concurrent.futures import ThreadPoolExecutor
import json
import time

import accounts
import auth
import platform_store as store
from locator import project_pages
from rdapi import API


def projects(org_id, generation):
    check(generation)
    api = API(org_id)
    try:
        items = project_pages(api.post, verify=lambda: check(generation))
        return [dict(id=p["id"], name=p["name"]) for p in items]
    finally:
        api.client.close()


def collect(orgs, generation):
    def one(org):
        try:
            return projects(int(org['id']), generation)
        except Exception:
            # Keep inaccessible organizations distinct from empty ones.
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(one, orgs))


def check(generation):
    if auth.generation() != generation:
        raise ValueError("登录状态已变化，请重新核验当前账号")


def cache_path():
    return store.state_dir() / 'login-projects.json'


def identity(state, generation):
    return [generation, state['user']['crm_id'], [str(o['id']) for o in state['organizations']]]


def prefetch(generation):
    try:
        check(generation)
        state = accounts.whoami()
        if not state['logged_in']:
            return
        groups = collect(state['organizations'], generation)
        with auth.session_lock():
            check(generation)
            path = cache_path()
            with path.open('w', encoding='utf8') as f:
                json.dump([identity(state, generation), time.time(), groups, [o.get('orgName') for o in state['organizations']]], f)
    except Exception:
        # QR login is already successful. The foreground call can fetch live.
        return


def take(state, generation):
    try:
        with auth.session_lock():
            check(generation)
            path = cache_path()
            key, when, groups = json.loads(path.read_text(encoding='utf8'))[:3]
            # Keep a successful, account-scoped snapshot until its original expiry.
            if key == identity(state, generation) and 0 <= time.time()-when < 300:
                if None in groups:
                    path.unlink(missing_ok=True)
                if len(groups) == len(state['organizations']):
                    return groups
    except (OSError, ValueError, TypeError):
        pass
    return None


def overview(*, refresh=False):
    generation = auth.generation()
    state = accounts.whoami()
    if not state['logged_in']:
        return state
    check(generation)
    orgs = state['organizations']
    groups = take(state, generation)
    cached = not refresh and groups is not None
    if not cached:
        groups = collect(orgs, generation)
        with auth.session_lock():
            check(generation)
            try:
                path = cache_path()
                if None not in groups:
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_text(json.dumps([identity(state, generation), time.time(), groups, [o.get('orgName') for o in state['organizations']]]), encoding='utf8')
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                pass
    state['projects_cached'] = cached
    check(generation)
    for org, items in zip(orgs, groups):
        org.update(projects=items, project_count=len(items) if items is not None else None)
    failed = [o['id'] for o in orgs if o['projects'] is None]
    state.update(project_total=sum(len(items or []) for items in groups),
                 projects_complete=not failed, failed_org_ids=failed)
    return state


def labels(api, generation, items=()):
    # Match the account, organization AND project. Project numbers are not global.
    org, pid = api.h['orgId'], api.h['projectId']
    names = {}
    try:
        with auth.session_lock():
            check(generation)
            snapshot = json.loads(cache_path().read_text(encoding='utf8'))
        (epoch, user, ids), when, groups = snapshot[:3]
        if (epoch == generation and str(user) not in ("", "0", "None") and str(user)==api.h['crmId']
                and 0 <= time.time()-when < 300 and org in ids):
            i=ids.index(org)
            names['project']=next((p['name'] for p in groups[i] or [] if str(p['id'])==pid),None)
            if len(snapshot)>3:
                names['org']=snapshot[3][i]
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    # Compact pages should never enumerate organizations or projects just for
    # labels. Fall back to this live page, then to the panel's numeric labels.
    for row in items:
        if str(row.get('projectId')) != pid or str(row.get('orgId', org)) != org:
            continue
        if not names.get('project') and row.get('projectName'):
            names['project'] = row['projectName']
        if not names.get('org') and str(row.get('orgId')) == org and row.get('orgName'):
            names['org'] = row['orgName']
        if names.get('org') and names.get('project'):
            break
    check(generation)
    return {k:v for k,v in names.items() if v}
