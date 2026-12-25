# -*- coding: utf-8 -*-
import sys
import types

if 'cv2' not in sys.modules:
    sys.modules['cv2'] = types.ModuleType('cv2')

_module = sys.modules['cv2']
if (not ('imdecode' in _module.__dict__ and 'resize' in _module.__dict__)
        and '__getattr__' not in _module.__dict__):

    def _lazy_getattr(name):
        from xdty_booking.solver.cv2_shim import install
        install(_module)
        try:
            return _module.__dict__[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    _module.__getattr__ = _lazy_getattr
