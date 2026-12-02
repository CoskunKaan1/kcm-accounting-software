from .styles import DARK_QSS, LIGHT_QSS

__all__ = [
    'MainWindow',
    'DARK_QSS',
    'LIGHT_QSS',
]


def __getattr__(name: str):
    if name == 'MainWindow':
        from .main_window import MainWindow
        return MainWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
