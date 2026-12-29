# Sync

What does a second run cost, when nothing changed? This runs the whole pipeline three times against three made-up registers on your own computer, and
counts what the server was asked for.

<!-- figure: sync -->

## Run

<!-- example: sync -->

## Method

- **First load.** Three files are downloaded, and three tables made.
- **Nothing changed.** Each server is still asked, with the marker (`ETag`) it gave last time. It answers `304`, and no byte of data moves.
- **One row changed.** One register has a new marker. It is downloaded, and its table is made again. The other two are left alone.

Two memories do this. minetl keeps each publisher's marker, and asks with it before it downloads. After that, [CocoIndex](https://cocoindex.io)
remembers each step by a hash of what goes into it, and runs it only when that differs.

## Next

- Not every server gives a marker that can be trusted. What happens then is in [changes](../read.md#changes).
- How far a change travels in the unified tables is on [Ripple](../ripple.md).
- To point this at a real publisher, write a [catalogue entry](../catalogue.md).
