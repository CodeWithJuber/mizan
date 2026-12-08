# Cookbook catalogue: source and licence

`catalog.json.gz` is the Cookbook's list of local models (docs/cookbook.md). It is
computed by `scripts/build_cookbook_catalog.py` (`--check` rebuilds it and compares
it byte for byte) from the source below, whose SHA-256 it records in its `source`
header. It holds facts only: names, parameter counts, attention shapes, context
lengths, licence ids, the first GGUF repository, capability codes, release dates and
download counts. No description, model card or other prose is kept.

| Source | Used | Licence |
|---|---|---|
| [llmfit](https://github.com/AlexsJones/llmfit) (Alex Jones), `llmfit-core/data/hf_models.json` at commit `95bfc5abfa21944cce647339c0ad2d3494980473`, SHA-256 `e671aeab755d283f32501eae8bcea24e5f5b0855e5c4a603d0cd5763bb90d6c1` | text-generation and image-text-to-text models with their whole attention shape, at least 100,000 Hugging Face downloads and a licence (530 of 22,062) | MIT |

Changes: the entries were filtered as above and reduced to the fields listed; the
use-case bucket (`category`) was computed with llmfit's own rule
(`UseCase::from_model`); quantized weights other than GGUF keep their label.

## llmfit's licence

MIT License

Copyright (c) 2026 Alex Jones

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
