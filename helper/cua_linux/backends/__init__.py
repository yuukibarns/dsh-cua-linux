from .gnome import GnomeBackend


def create_backend(name, options, env=None):
    return GnomeBackend(options)
