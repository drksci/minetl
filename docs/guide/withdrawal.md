# Withdrawal

When a publisher objects, or a licence requires it, everything of one source is taken out of both datasets with one command. Without `--confirm` it only says what would go:

```sh "withdraw"
python -m minetl.runner withdraw <source> --reason "the publisher asked us to"
```

## Steps

1. In its [catalogue entry](catalogue.md), set `redistribute: no` and `not_filled: terms`. Until then the command refuses, because the next
   run would publish the source again. The entry itself stays, to say why nothing is read.
2. Run the command above, and read what would go.
3. Run it again with `--confirm`. The reason is public: it is the commit message.
4. Do a `run`. The tables made from several sources, the lists and the cards still hold the source's facts until it has made them without it.

## Effect

The command deletes the files whose path is the source's, in one commit to each dataset, which also
takes it out of the list of tables in the README and out of the manifest. It writes nothing else. It reads the datasets and never the
store here, so it can be run from any machine. It ends by counting what is gone and what is left. If it stops in between, run it again: until it is
finished, `status` and `run` say "withdrawal not finished". A source that lists the files of another is taken down together with it, once both
are marked.

## History

**Earlier commits on Hugging Face still hold all of it**, for anyone who has their id. Removing that history cannot be undone, and is a
separate and deliberate step, never part of a run. The store on the machine keeps its copy.

The code is in [`runner/withdraw.py`](../../src/minetl/runner/withdraw.py).
