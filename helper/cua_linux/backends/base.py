from abc import ABC, abstractmethod


class Backend(ABC):
    name = "unknown"

    @abstractmethod
    def list_windows(self) -> list:
        raise NotImplementedError

    def focused_window(self):
        for window in self.list_windows():
            if window.focused:
                return window
        return None

    def focused_id(self) -> str | None:
        window = self.focused_window()
        return window.id if window is not None else None

    @abstractmethod
    def _focus(self, window) -> None:
        raise NotImplementedError

    def activate(self, window) -> bool:
        before = self.focused_id()
        self._focus(window)
        return before != self.focused_id()

    def _restore(self, window) -> None:
        self._focus(window)

    def show(self, window) -> bool:
        before = self.focused_id()
        if window.minimized:
            self._restore(window)
        else:
            self._focus(window)
        return before != self.focused_id()

    @abstractmethod
    def capture(self, window) -> tuple[bytes, int, int]:
        raise NotImplementedError

    @abstractmethod
    def input(self):
        raise NotImplementedError

    @abstractmethod
    def clipboard(self):
        raise NotImplementedError

    @abstractmethod
    def permissions(self) -> dict:
        raise NotImplementedError

    def describe(self) -> str:
        return self.name

    def close(self) -> None:
        return None
