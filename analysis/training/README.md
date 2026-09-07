# Semantic judge training seed

`semantic_judge_seed.jsonl` is a manually curated seed set for local semantic
judges. Each line contains a task, the original query, the response text, the
language, the entities supplied to the judge, and the expected structured
output.

The labels describe only observable response text. `evidence_text` must remain
a literal substring of `response_text`; the application, not the model, is
responsible for calculating character spans.

This is a seed set, not a production-quality fine-tuning corpus. Before a real
QLoRA run, expand it with reviewed examples, hard negatives, paraphrases,
multiple languages, and a held-out evaluation set that never appears in
training.

The local Ollama model can use these records immediately as few-shot examples.
Actual weight tuning requires the base Hugging Face model, a training runtime
such as PEFT/TRL, and then exporting the tuned model back to an Ollama format.
