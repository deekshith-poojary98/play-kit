# Playing over a network

Several computers can play together. One program is the **host**, and the others join it. They send
each other messages: numbers, text, lists, and dictionaries. This page needs Play-Kit 0.2.0.

## The smallest example

The host lets others in, and answers:

```python
import play_kit as pk

app = pk.create_app(400, 300, "Host")
host = pk.Host("Echo")
label = app.add(pk.Text(f"Join at {host.address}", 200, 150, size=20))


@host.on_join
def joined(player):
    label.text = f"{player.name} is here"


@host.on_message
def receive(player, message):
    player.send(["You said", message])


@app.on_update
def update():
    host.update()


@app.on_stop
def stop():
    host.close()


app.start()
```

The others connect to the address that the host shows:

```python
import play_kit as pk

app = pk.create_app(400, 300, "Player")
connection = pk.Connection("Echo", "127.0.0.1", name="Ada")
label = app.add(pk.Text("Connecting...", 200, 150, size=20))


@connection.on_open
def ready():
    connection.send("Hello")


@connection.on_message
def receive(message):
    label.text = str(message)


@connection.on_lost
def lost(reason):
    label.text = reason


@app.on_update
def update():
    connection.update()


@app.on_stop
def stop():
    connection.close()


app.start()
```

- The first word is the name of the game. Only programs with the same one can talk to each other.
- `127.0.0.1` is always your own computer. So you can try both programs on one.
- Call `update()` once in every update. Everything happens there, also your functions. Nothing runs
  at the same time as the rest of your program.
- Connecting takes a moment, but never holds up the program.

`examples/18_network.py` is a complete program with a menu, moving dots, and a chat.

## Find games nearby

Nobody likes to type addresses. `GameSearch` finds the hosts on the local network:

```python
import play_kit as pk

app = pk.create_app(400, 300, "Search")
search = pk.GameSearch("Echo")
label = app.add(pk.Text("Searching...", 200, 150, size=20))


@app.on_update
def update():
    search.update()
    if search.found:
        game = search.found[0]
        label.text = f"{game.address}: {game.players} of {game.most} players"


@app.on_stop
def stop():
    search.close()


app.start()
```

Some networks, such as those of schools and hotels, do not allow this. Let players type an address
as well.

## Positions, thirty times a second

Usually, every message arrives, in the right order. If one gets lost on the way, the next ones wait
until it has been sent again. For positions that is wrong: a newer one is on its way already. Send
them with `fast=True`. Such a message may get lost, and never holds up another:

```py
app.every(1 / 30, lambda: connection.send({"x": ship.x, "y": ship.y}, fast=True))
```

Twenty to thirty times a second is enough. On the other side, let objects glide to the new place, so
that they move smoothly:

```py
app.glide(other, 1 / 30, x=message["x"], y=message["y"], ease="steady")
```

## Who decides?

In the simplest design, the host runs the game. The players only send what they want to do ("left",
"shoot"), and the host tells everyone what happened. Then all see the same game, and it is hard to
cheat.

- `host.send(message)` goes to all players, and `but=player` leaves one out.
- `host.players` lists them, and `player.close()` sends one away.
- `connection.delay` is how many seconds a message needs to get there.

## Safety

- **Messages can be wrong, or made up.** Players can change their program and send anything. Check
  every message before you use it: is it a dictionary, is the number a number, is it possible?
  Messages are only data. They can't run code on your computer.
- **Messages are not encrypted.** Never send passwords or anything private.
- **Anyone who can reach the host can join.** `most` limits how many, and `only_here=True` lets in
  only programs on the same computer.

## Over the internet

On one network at home, it works right away. The system may ask whether your program may receive
connections: say yes on the host. Over the internet, the router of the host must pass on port 50500,
for TCP and UDP. That is a setting of the router, which Play-Kit can't change. Many mobile networks
do not allow it at all.

This has been tested with several programs on one computer, with lost, late, and broken messages.
It has not been tested between different computers, or over the internet.
