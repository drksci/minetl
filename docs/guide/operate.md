# Operate

minetl is one program that starts, works and exits. There is no service to keep up and no database to look after. If a run is killed, the next one goes
on from there.

```sh
python -m minetl.runner run       # fetch, decode, check and publish what is due
python -m minetl.runner status    # what is left, and what needs a person
```

```text title="Output of status"
due 1
due         au_act_minocc  not published yet
```

`status` puts each source in one of nine [states](runs.md#states), and prints a line for those that are not finished.

| Page | Answers |
|---|---|
| [Runs](runs.md) | What does a run do, when, on how many computers, and what if something fails? |
| [Withdrawal](withdrawal.md) | How is a source taken down, if its publisher objects? |
| [Settings](settings.md) | What can be set, and which limits hold? |
| [CLI](cli.md) | How is it installed, and which command does what? |

A first run of one small source takes [three commands](cli.md#start), needs no account and publishes nothing.
