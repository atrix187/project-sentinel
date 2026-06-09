# Package init

# Patch pynput compatibility with Python 3.13 (issue with _ThreadHandle vs _handle)
try:
    from pynput._util import AbstractListener

    class ThreadHandleWrapper:
        def __init__(self, native_handle, pynput_method):
            self._native = native_handle
            self._pynput_method = pynput_method

        @property
        def ident(self):
            return self._native.ident

        def is_done(self):
            return self._native.is_done()

        def join(self, timeout=None):
            return self._native.join(timeout)

        def _set_done(self):
            return self._native._set_done()

        def __call__(self, *args, **kwargs):
            return self._pynput_method(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._native, name)

    @property
    def patched_handle(self):
        native = getattr(self, '_real_thread_handle', None)
        
        # Resolve the original _handle method from the subclasses in MRO
        pynput_method = None
        for cls in type(self).__mro__:
            if cls is AbstractListener:
                continue
            if '_handle' in cls.__dict__:
                val = cls.__dict__['_handle']
                if not isinstance(val, property):
                    pynput_method = val.__get__(self, type(self))
                    break
                    
        if pynput_method is None:
            def dummy(*args, **kwargs):
                raise NotImplementedError()
            pynput_method = dummy
            
        if native is not None:
            return ThreadHandleWrapper(native, pynput_method)
        return pynput_method

    @patched_handle.setter
    def patched_handle(self, val):
        self._real_thread_handle = val

    # Set the property on AbstractListener
    AbstractListener._handle = patched_handle

except ImportError:
    pass
