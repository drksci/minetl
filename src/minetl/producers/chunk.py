"""Cuts each document's text into passages of a target number of tokens.

The `chunk_text` producer. Pure: documents in, chunks out.

A chunk is a span of `document.text` of at most the target number of tokens, cut at paragraphs where it can be. It
carries the page as numbered in the publisher's Word file for the section it starts in, never a scan's page, and its
token count by the tokenizer named on the row: `[CLS]` and `[SEP]` included, as the model that will read it counts them.
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

import pyarrow as pa
from semantic_text_splitter import TextSplitter
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, processors

from minetl.contracts import Origin
from minetl.contracts.states import Cost
from minetl.producers.spec import Output, ProducerSpec

CHUNK_TEXT = ProducerSpec(
    id="chunk_text",
    version=1,
    outputs=(Output("chunk", id=("chunk_id",), origin=Origin.DERIVED),),
    cost=Cost.CPU,
)

CHUNK_SCHEMA = pa.schema(
    [
        ("chunk_id", pa.string()),
        ("document_id", pa.string()),
        ("span_start", pa.int32()),
        ("span_end", pa.int32()),
        ("text", pa.string()),
        ("word_page", pa.int32()),
        ("token_count", pa.int32()),
        ("tokenizer", pa.string()),
    ]
)


def bert_tokenizer(vocabulary: str) -> Tokenizer:
    """The uncased BERT WordPiece tokenizer of a vocabulary file, one word a line."""
    vocab = {word: n for n, word in enumerate(vocabulary.split("\n")) if word}
    out = Tokenizer(models.WordPiece(vocab=vocab, unk_token="[UNK]"))
    out.normalizer = normalizers.BertNormalizer(lowercase=True)
    out.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    out.post_processor = processors.BertProcessing(("[SEP]", vocab["[SEP]"]), ("[CLS]", vocab["[CLS]"]))
    out.add_special_tokens(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"])
    return out


def chunk_text(documents: pa.Table, tokenizer: Tokenizer, *, name: str, target_tokens: int) -> dict[str, pa.Table]:
    """`documents` needs `id`, `text` and `word_pages`; a document with no text has no chunk."""
    added = len(tokenizer.encode("").ids)  # `[CLS]` and `[SEP]`, which the splitter's own sizing leaves out
    splitter = TextSplitter.from_huggingface_tokenizer(tokenizer, target_tokens - added)
    rows: list[dict[str, Any]] = []
    for batch in documents.to_batches(max_chunksize=1):  # one document's text as Python strings at a time
        document = batch.to_pylist()[0]
        if document["text"] is None:
            continue
        starts = [p["span_start"] for p in document["word_pages"]]
        found = splitter.chunk_indices(document["text"])
        counts = [len(e.ids) for e in tokenizer.encode_batch([text for _, text in found])]
        for n, ((start, text), count) in enumerate(zip(found, counts, strict=True)):
            rows.append(
                {
                    "chunk_id": f"{document['id']}/c{n}",
                    "document_id": document["id"],
                    "span_start": start,
                    "span_end": start + len(text),
                    "text": text,
                    "word_page": document["word_pages"][bisect_right(starts, start) - 1]["word_page"],
                    "token_count": count,
                    "tokenizer": name,
                }
            )
    return {"chunk": pa.Table.from_pylist(rows, schema=CHUNK_SCHEMA)}
