"""A game for several computers on one network. Start it twice to try it on one.

One player hosts, and the others join. Move with the arrow keys, and press Enter to write.
"""

import play_kit as pk

GAME = "Play-Kit dots"
COLORS = ["tomato", "gold", "#7bc47f", "#58a6ff", "violet", "orange", "aqua", "white"]

app = pk.create_app(800, 600, "Network", background="#141925")
menu, room = pk.Scene(), pk.Scene()
app.scene = menu

name = menu.add(pk.TextField(400, 190, hint="Your name", most=12))
address = menu.add(pk.TextField(330, 350, 300, hint="Address of the host", most=40))
host_button = menu.add(pk.Button("Host a game", 400, 250, 260))
join_button = menu.add(pk.Button("Join", 560, 350, 120))
status = menu.add(pk.Text("Looking for games on this network...", 400, 430, size=16, color="gray"))
menu.add(pk.Text("Dots", 400, 100, size=56))

search: pk.GameSearch | None = None
host: pk.Host | None = None
connection: pk.Connection | None = None

me = room.add(pk.Circle(400, 300, 16, fill="white"))
others: dict[int, pk.Group] = {}  # by the number that the host gave to each player
numbers: dict[pk.Connection, int] = {}  # only the host uses this
my_number = 0
lines = room.add(pk.Text("", 400, 500, size=16, color="#9aa7c4", wrap=700))
chat = room.add(pk.TextField(400, 570, 700, hint="Write something, and press Enter"))
history: list[str] = []


def say(text: str) -> None:
    history.append(text[:120])
    lines.text = "\n".join(history[-5:])


def show(number: int, x: float, y: float) -> None:
    """Glide the dot of another player to its new place, as messages come only now and then."""
    if number not in others:
        color = COLORS[number % len(COLORS)]
        others[number] = room.add(pk.Group(pk.Circle(0, 0, 16, fill=color), x=x, y=y))
    app.glide(others[number], 0.1, x=x, y=y, ease="steady")


def forget(number: int) -> None:
    if number in others:
        room.remove(others.pop(number))


def place(message: dict[str, object]) -> tuple[float, float] | None:
    """The place in a message, or None. Anyone can send anything, so never trust it."""
    x, y = message.get("x"), message.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return min(max(x, 0), 800), min(max(y, 0), 600)
    return None


# The host -----------------------------------------------------------------------------------


@host_button.on_click
def start_host() -> None:
    global host
    try:
        host = pk.Host(GAME)
    except pk.NetworkError as error:
        status.text = str(error)
        return
    host.on_join(joined)
    host.on_leave(left)
    host.on_message(from_player)
    me.fill = COLORS[0]
    say(f"Others can join at {host.address}")
    app.scene = room


def joined(player: pk.Connection) -> None:
    assert host is not None
    free = next(n for n in range(1, 100) if n not in numbers.values())
    numbers[player] = free
    player.send({"kind": "welcome", "number": free})
    tell_all(f"{player.name or 'Someone'} is here")


def left(player: pk.Connection) -> None:
    assert host is not None
    number = numbers.pop(player)
    forget(number)
    host.send({"kind": "gone", "number": number})
    tell_all(f"{player.name or 'Someone'} left")


def from_player(player: pk.Connection, message: object) -> None:
    assert host is not None
    if not isinstance(message, dict):
        return
    spot = place(message)
    if spot is not None:
        show(numbers[player], *spot)
        news = {"kind": "move", "number": numbers[player], "x": spot[0], "y": spot[1]}
        host.send(news, fast=True, but=player)
    elif isinstance(message.get("text"), str):
        tell_all(f"{player.name or 'Someone'}: {message['text']}")


def tell_all(text: str) -> None:
    say(text)
    if host is not None:
        host.send({"kind": "text", "text": text})


# The others ---------------------------------------------------------------------------------


@join_button.on_click
def join() -> None:
    global connection
    if connection is not None:
        connection.close()
    where = address.text.strip() or "127.0.0.1"
    status.text = f"Calling {where}..."
    connection = pk.Connection(GAME, where, name=name.text)
    connection.on_message(from_host)
    connection.on_lost(lost)


def from_host(message: dict[str, object]) -> None:
    global my_number
    kind, number = message.get("kind"), message.get("number")
    if kind == "welcome" and isinstance(number, int):
        my_number = number
        me.fill = COLORS[number % len(COLORS)]
        app.scene = room
    elif kind == "text":
        say(str(message.get("text")))
    elif kind == "gone" and isinstance(number, int):
        forget(number)
    elif kind == "move" and isinstance(number, int) and number != my_number:
        spot = place(message)
        if spot is not None:
            show(number, *spot)


def lost(reason: str) -> None:
    for number in list(others):
        forget(number)
    status.text = reason
    app.scene = menu


# Both ---------------------------------------------------------------------------------------


@menu.on_enter
def look_for_games() -> None:
    global search
    if search is None and __name__ == "__main__":
        try:
            search = pk.GameSearch(GAME)
        except pk.NetworkError:
            status.text = "This network can't be searched. Type the address of the host."


@menu.on_update
def find_games() -> None:
    if search is None:
        return
    search.update()
    if search.found and not address.text:
        address.text = search.found[0].address
        status.text = "Found a game. Press Join."


@chat.on_submit
def write(text: str) -> None:
    chat.text = ""
    if host is not None:
        tell_all(f"{name.text or 'Host'}: {text}")
    elif connection is not None:
        connection.send({"text": text})


@room.on_key_press
def start_writing(key: str) -> None:
    if key == "enter":
        app.focus = chat


@room.on_update
def move(frame: pk.Frame) -> None:
    keys = app.keyboard
    me.x += (keys.is_down("right") - keys.is_down("left")) * 250 * frame.dt
    me.y += (keys.is_down("down") - keys.is_down("up")) * 250 * frame.dt
    me.x, me.y = min(max(me.x, 16), 784), min(max(me.y, 16), 440)


def send_place() -> None:
    """Twenty times a second is enough. A lost one does not matter, so they go fast."""
    if host is not None:
        host.send({"kind": "move", "number": 0, "x": me.x, "y": me.y}, fast=True)
    elif connection is not None and app.scene is room:
        connection.send({"x": me.x, "y": me.y}, fast=True)


app.every(0.05, send_place)


@app.on_update
def network() -> None:
    if host is not None:
        host.update()
    if connection is not None:
        connection.update()


@app.on_stop
def goodbye() -> None:
    for thing in (host, connection, search):
        if thing is not None:
            thing.close()


if __name__ == "__main__":
    app.start()
