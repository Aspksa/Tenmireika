"""One serial, interruptible scheduler. No credentials in SQLite or logs."""
from contextlib import closing
import os
import sqlite3
import time

import luna
import luna_store as store
import luna_tracking


def memory_mb():
    try:
        if os.name=='nt':
            import ctypes as c

            class ProcessMemory(c.Structure):
                _fields_ = [('size',c.c_uint32),('faults',c.c_uint32),
                            ('peak',c.c_size_t),('working_set',c.c_size_t),('other',c.c_size_t*6)]

            counters = ProcessMemory()
            counters.size = c.sizeof(counters)
            current = c.windll.kernel32.GetCurrentProcess
            current.restype = c.c_void_p
            if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(current()),c.byref(counters),counters.size):
                return round(counters.working_set/1048576,1)
            return None
        with open('/proc/self/statm',encoding='ascii') as f:
            return round(int(f.read().split()[1])*os.sysconf('SC_PAGE_SIZE')/1048576,1)
    except (OSError,ValueError,AttributeError,IndexError):
        return None


class Worker:
    def __init__(self, owner):
        self.owner = owner
        self.path = owner.analytics.path
        self.keys = {}
        self.enabled = set()
        self.pending = set()
        self.current = None
        self.generation = {}
        self.last = None
        self.cpu_sample = (time.monotonic(),time.process_time())
        self.cpu = None
        self.error = ''
        self.backed_up = None
        with closing(sqlite3.connect(self.path)) as db:
            self.enabled = {r[0] for r in db.execute('SELECT gid FROM lab_groups WHERE enabled=1')}

    def clear(self,gid):
        self.generation[gid] = self.generation.get(gid,0)+1
        self.pending.discard(gid)
        self.enabled.discard(gid)
        self.keys.pop(gid,None)
        if self.last and self.last['id']==gid:
            self.last = None

    def summary(self):
        return dict(active=len(self.enabled),current=self.current,last=self.last,error=self.error)

    def handle(self,gid,data):
        action = data['action']
        with closing(sqlite3.connect(self.path)) as db,db:
            if action=='labSwitch':
                enabled = data.get('enabled')
                if type(enabled) is not bool:
                    raise ValueError
                store.configure(db,gid,enabled)
                if enabled:
                    self.enabled.add(gid)
                else:
                    self.clear(gid)
            elif action=='labRun':
                self.pending.add(gid)
            elif action=='labKey':
                if gid not in self.enabled:
                    raise ValueError
                if data.get('key'):
                    from vk_community import token
                    self.keys[gid] = token(data['key'])
                    db.execute("UPDATE lab_jobs SET due=0,retries=0 WHERE gid=? AND kind IN ('wall','stats','analyze')",(gid,))
                else:
                    self.keys.pop(gid,None)
                self.generation[gid] = self.generation.get(gid,0)+1
            if action!='labStatus':
                self.owner.wake.set()
            result = store.status(db,gid)
        now,cpu = time.monotonic(),time.process_time()
        elapsed = now-self.cpu_sample[0]
        if elapsed>=1:
            self.cpu = round(100*(cpu-self.cpu_sample[1])/elapsed,1)
            self.cpu_sample = (now,cpu)
        return dict(result,**self.summary(),key=gid in self.keys,queued=gid in self.pending,
                    dbSize=self.path.stat().st_size,cpu=self.cpu,memory=memory_mb())

    def backup(self):
        today = luna.today()
        if self.backed_up == today:
            return
        with closing(sqlite3.connect(self.path)) as db,db:
            stamp = db.execute("SELECT max(stamp) FROM lab_events WHERE gid=0 AND status='ok'").fetchone()[0]
            if not stamp or luna.datetime.fromtimestamp(stamp,luna.MSK).date()!=today:
                store.backup(self.path,today)
                store.finish(db,0,'backup','ok')
            self.backed_up = today

    def valid(self,gid,entry,generation,manual):
        return (not self.owner.stopped.is_set() and self.owner.groups.get(gid) is entry
                and self.generation.get(gid,0)==generation and (manual or gid in self.enabled))

    def execute(self,gid,kinds):
        from vk_community import VKError, group_info, member_sample, stats, wall_sample
        kind = kinds[0]
        manual = kind=='manual'
        host = self.owner
        with host.lock:
            entry = host.groups.get(gid)
            generation = self.generation.get(gid,0)
            if not entry or not self.valid(gid,entry,generation,manual):
                return
            if manual:
                if gid not in self.pending:
                    return
                self.pending.discard(gid)
            if kind in store.USER_KEY and gid not in self.keys:
                return
            user_key = self.keys.get(gid)
            group, key, _ = entry
            self.current = dict(id=gid,kind=kind,stamp=int(time.time()))
        status,detail,signal = 'ok','',False

        def cancelled():
            with host.lock:
                return not self.valid(gid,entry,generation,manual)

        try:
            if kind=='members':
                result = group_info(key)
                if result['id']!=gid or result['members'] is None:
                    raise VKError('ВК не вернул число участников.')
            elif kind=='wall':
                result = wall_sample(user_key,gid,group['members'],cancelled)
                if result:
                    detail = ' '.join(result['warnings'])
            elif kind=='stats':
                result = stats(user_key,gid)
            elif kind=='audience':
                result = member_sample(key,gid,cancelled)
            else:
                self.backup()
            with host.lock:
                if not self.valid(gid,entry,generation,manual):
                    status = 'cancelled'
                    return
                if kind=='members':
                    host._store(result,key)
                elif kind in store.REMOTE:
                    rows = result if kind=='stats' else {luna.today().isoformat():result}
                    host.analytics.record(gid,kind,rows)
                else:
                    report = host.analytics.report(gid,group=group,request={'action':'report'},
                                                   auto=not manual and bool(user_key))
                    sizes = {i:g[0].get('members') for i,g in host.groups.items()}
                    with closing(sqlite3.connect(self.path)) as db,db:
                        run = store.build(db,gid,luna.today(),report,sizes,kind)
                    signal = any(t['signal'] for t in run['tests'])
                    detail = 'Постов — '+str(run['features']['count'])
        except VKError as exc:
            status,detail = 'error',str(exc)
        except (OSError,sqlite3.Error):
            status,detail = 'error','Проверьте базу, свободное место и доступ к папке data.'
        except (ValueError,KeyError,TypeError,ArithmeticError,IndexError):
            status,detail = 'error','Не удалось обработать данные. Обновите источники.'
        finally:
            with host.lock:
                self.current = None
                if (status!='cancelled' and gid in host.groups and not host.stopped.is_set()
                        and generation==self.generation.get(gid,0)):
                    with closing(sqlite3.connect(self.path)) as db,db:
                        if status=='error' and kind in ('members','stats','wall'):
                            luna_tracking.failed(db,gid,kind,int(time.time()))
                        for task in kinds:
                            store.finish(db,gid,task,status,detail)
                    self.last = dict(id=gid,kind=kind,stamp=int(time.time()),status=status,signal=signal)

    def tick(self):
        host = self.owner
        if host.warning or not (self.pending or self.enabled):
            return
        with host.lock:
            requests = list(self.pending)
            with closing(sqlite3.connect(self.path)) as db:
                due = store.due(db,int(time.time()))
        for gid in requests:
            self.execute(gid,['manual'])
        local = {}
        for gid,kind in due:
            if host.stopped.is_set() or host.wake.is_set():
                return
            if kind in store.REMOTE:
                self.execute(gid,[kind])
            else:
                local.setdefault(gid,[]).append(kind)
        # Reuse a single calculation for coincident tasks after all groups have been sampled.
        for gid,tasks in local.items():
            if host.stopped.is_set() or host.wake.is_set():
                return
            tasks.sort(key=lambda k:-store.PERIODS[k] if k in ('review','train') else 0)
            self.execute(gid,tasks)
