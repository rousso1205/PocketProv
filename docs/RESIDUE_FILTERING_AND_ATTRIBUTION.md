# Residue Filtering And Target Attribution

This milestone adds deterministic residue-like artifact filtering and
clause-level target attribution for extracted literature residue mentions.

## Deterministic Filtering

The filter rejects residue-like artifacts before target attribution:

- His6 and polyhistidine tags;
- crystallographic space groups such as P21;
- ligand atom positions such as C-3, C-4', C2, and N-1;
- figure and table numbers;
- citation and journal-volume notation;
- malformed amino-acid names;
- unsupported one-letter residue notation without protein-binding context.

Valid three-letter residue notation such as Lys85, Asp133, and Val135 is
preserved. Explicit chain notation such as A:LYS85 is preserved when present.
Every rejected mention preserves source notation, evidence, rejection reason,
and section metadata when available.

## Clause-Level Target Attribution

Target attribution operates on the evidence clause for each retained residue
mention, not on the whole document. The deterministic logic handles comparison
phrases such as whereas, while, compared with, unlike, and in contrast.

Requested target aliases are matched case-insensitively. Comparison-protein
residues are rejected with an explicit reason instead of being silently removed.

Mandatory behavior:

- Asn64 in a GSK3B clause is retained.
- Glu64 and Phe162 in a DAPK1 comparison clause are rejected.

## LLM Fallback

The provider-independent LLM client is used only when deterministic
clause-level attribution remains ambiguous. The fallback prompt contains only
the supporting clause and residue mention, not the full article.

If verification fails or returns malformed JSON, the mention is rejected as
ambiguous rather than silently accepted.

## Boundaries

This milestone does not implement full literature refinement, PDB mapping,
spatial clustering, Fpocket, pocket matching, or Streamlit orchestration.
