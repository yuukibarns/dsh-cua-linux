from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    """One compositor window with global logical geometry and output scale."""

    id: str
    app_id: str
    title: str
    pid: int | None
    x: float
    y: float
    width: float
    height: float
    scale: float = 1.0
    output: str | None = None
    focused: bool = False
    visible: bool = True
    minimized: bool = False
    workspace: str | None = None
    xwayland: bool = False
    floating: bool | None = None

    @property
    def physical_x(self) -> int:
        return round(self.x * self.scale)

    @property
    def physical_y(self) -> int:
        return round(self.y * self.scale)

    @property
    def physical_width(self) -> int:
        return max(1, round(self.width * self.scale))

    @property
    def physical_height(self) -> int:
        return max(1, round(self.height * self.scale))

    @property
    def region(self) -> str:
        return f"{round(self.x)},{round(self.y)} {max(1, round(self.width))}x{max(1, round(self.height))}"

    @property
    def is_on_screen(self) -> bool:
        return (self.visible or self.focused) and not self.minimized

    def api(self, app_name: str) -> dict:
        return {
            "windowId": self.id,
            "appName": app_name,
            "title": self.title,
            "bounds": {
                "x": self.physical_x,
                "y": self.physical_y,
                "width": self.physical_width,
                "height": self.physical_height,
            },
            "isOnScreen": self.is_on_screen,
            "onCurrentSpace": None,
        }

    def global_point(self, local_x: float, local_y: float) -> tuple[int, int]:
        """Convert a window-relative physical point to a global physical point."""
        return (
            self.physical_x + round(local_x),
            self.physical_y + round(local_y),
        )
