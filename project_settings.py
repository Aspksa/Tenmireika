"""Per-project Cloud.ru settings. Never return credentials to the browser."""
import base64
import json
import os
import re
import tempfile
from threading import Lock


def windows_secret(data, decrypt=False):
    """Use Windows DPAPI for the current Windows user, with no UI prompts."""
    import ctypes as ct
    from ctypes import wintypes

    class Blob(ct.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ct.c_void_p)]

    crypt = ct.WinDLL('crypt32', use_last_error=True)
    release = ct.WinDLL('kernel32').LocalFree
    release.argtypes = [ct.c_void_p]
    release.restype = ct.c_void_p
    transform = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    transform.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p,
                          ct.c_void_p, wintypes.DWORD, ct.POINTER(Blob)]
    transform.restype = wintypes.BOOL
    buffer = ct.create_string_buffer(data)
    source = Blob(len(data), ct.addressof(buffer))
    output = Blob()
    if not transform(ct.byref(source), None, None, None, None, 1, ct.byref(output)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(output.data, output.size)
    finally:
        release(output.data)


def write_private(path, settings):
    # The temporary file is owner-only on POSIX. Replace after the entire write.
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as file:
            json.dump(settings, file)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def valid_model(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/+-]{0,199}', value))


class ProjectSettings:
    def __init__(self, path, key, model):
        self.path = path
        self.lock = Lock()
        self.fallback = key
        self.saved = ''
        self.model = model
        self.enabled = bool(key)
        self.warning = False
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or not valid_model(data.get('model')):
                raise ValueError
            self.model = data['model']
            if 'dpapi' in data:
                if os.name != 'nt':
                    raise ValueError
                self.saved = windows_secret(base64.b64decode(data['dpapi'], validate=True),
                                            decrypt=True).decode('ascii')
            elif 'key' in data:
                if os.name == 'nt' or path.stat().st_mode & 0o077:
                    raise ValueError
                self.saved = data['key']
                if not isinstance(self.saved, str):
                    raise ValueError
            self.enabled = data.get('enabled') is True
        except (OSError, ValueError, TypeError):
            self.warning = True
            self.saved = ''
            self.enabled = False

    def snapshot(self):
        with self.lock:
            key = self.saved or self.fallback
            return (key if self.enabled else ''), self.model

    def public(self):
        with self.lock:
            return {
                'selectedModel': self.model,
                'model': self.model if self.enabled and (self.saved or self.fallback) else None,
                'hasKey': bool(self.saved or self.fallback),
                'savedKey': bool(self.saved),
                'windows': os.name == 'nt',
                'readError': self.warning,
            }

    def update(self, data):
        if not isinstance(data, dict) or not valid_model(data.get('model')):
            raise ValueError
        value = data.get('key', '')
        enabled = data.get('enabled')
        if not isinstance(value, str) or type(enabled) is not bool:
            raise ValueError
        value = value.strip()
        if value and not re.fullmatch(r'[!-~]{1,8192}', value):
            raise ValueError
        with self.lock:
            saved = value or self.saved
            if data.get('remove') is True:
                saved, enabled = '', False
            if enabled and not (saved or self.fallback):
                raise ValueError
            settings = {'model': data['model'], 'enabled': enabled}
            if saved:
                if os.name == 'nt':
                    protected = windows_secret(saved.encode('ascii'))
                    settings['dpapi'] = base64.b64encode(protected).decode('ascii')
                else:
                    settings['key'] = saved
            write_private(self.path, settings)
            self.saved, self.model, self.enabled = saved, settings['model'], enabled
            self.warning = False
