# View color legends

## Integration choice

Three approaches were considered:

1. **Bake the legend into the snapshot.** Portable and faithful, but not searchable,
   not accessible as text, and awkward at narrow widths. It also duplicates colors
   for comparative views. Useful for an eventual report/image export.
2. **Save a separate native legend image.** Paraver already supports this; it is a
   good archival fallback, but cannot expose exact code labels as browser text.
3. **Capture a structured legend from the live view (implemented).** Store the
   exact labels and colors alongside the CFG/snapshot, then render a responsive
   browser legend. This preserves the visual mapping at capture time without
   guessing a palette from CFGs, screenshots, or today's PCF/preferences.

A view's histogram numerical table is not its color legend. Histogram semantic
colors and the optional colored control/header scale are separate legends.

## Existing Paraver exports checked

The matching local Paraver sources expose:

- Timeline **Save Image**: snapshot, image plus scale, or separate legend;
  `wxparaver-4.12.0/src/wxparaver/src/gtimeline.cpp`,
  `gTimeline::openSaveImageDialog` / `saveImageLegend`.
- Histogram **Save Image**: semantic legend, plus a separate control legend when
  `getFirstRowColored()` is enabled; `src/wxparaver/src/ghistogram.cpp`.
- Timeline text export creates a companion `.legend.csv` through
  `TextOutput::dumpWindow` and `CSVSymbolsParser::dumpToFile` in the kernel.
  `printEvent` writes a semantic value (or range), quoted label, and `r,g,b`.
  Thus this file **does contain colors**, not just names. Gradient export groups
  observed equal-color values into ranges; it is not an explicit continuous
  scale contract and does not capture histogram control/header legends. Native
  text-export precision and quoting are also different from the JSON handoff.
  It must not be mistaken for a histogram numerical table.

A real renderer probe reproduced `0.000000 "End" 246,245,244` and
`14.000000 "Test kernel" 2,255,177` in a categorical `.legend.csv`. A native
CSVSymbolsParser probe also reproduced omission of a final multi-value gradient
range by the matching exporter's closing conditional. These files remain raw
assets; automatic conversion/backfill from legacy CSV legends is not implemented.

The matching local sources are the implementation authority for this build.

## Storage and CLI

`capture --legend FILE` imports a version-1 JSON document as an immutable managed
artifact with `role:"legend"`. It is validated before committing a capture. The
original JSON is retained, not replaced by browser-generated colors.

Shape:

```json
{
  "version": 1,
  "legends": [{
    "role": "semantic",
    "kind": "categorical",
    "title": "MPI calls",
    "entries": [{"value": "1", "label": "MPI_Send", "color": "#123abc"}]
  }]
}
```

Gradient legends use `kind:"gradient"`, optional exact `min`/`max` strings and
`scale`, with `entries[].position` normalized into `[0,1]`. Positions describe the
captured scale; the website does not infer a linear/log transform from values.
Codes and bounds are strings so wide identifiers and original decimal text are
not lost to JavaScript number conversion.

Read responses add `view.legend` with a status, legends, diagnostic, and managed
source artifact descriptor (`source_artifact.path`, size, hash, role). Individual
legends may carry a `diagnostics` string array; native extraction uses it to
disclose sample interpolation and constant/invalid scale ranges. The read model checks containment, file bounds and checksum;
it does not rewrite evidence or historical revisions. Older captures without
structured legends remain usable and explicitly show that no legend was captured.
Numerical regeneration does not reconstruct or overwrite the captured palette.

The patched **Run → Save evidence to PEDRI…** path writes `view-N.legend.json` directly
from `ScaleImageGenerator::evidenceLegends()` before invoking the vault CLI with
`--legend`. It reuses native labels and actual color calculations, including
21 native gradient samples, histogram statistic/control scales, and special
below/above-range and zero swatches. A failed export/import retains staging for
recovery. The same private custom GUI must be rebuilt/installed to gain this path;
an already-running older process does not acquire it from source changes.

## Website

Each view inspector displays its own **Color legend** beside the captured view:

- Categorical colors: compact swatches, exact code, readable label. Large lists
  have a local code/label search and a bounded scroll area.
- Gradient colors: a horizontal ramp using supplied positions, exact endpoint
  labels, explicit scale name, and expandable captured samples. Without valid
  positions, only color samples are shown rather than inventing a scale.
- Histogram control colors remain distinct from semantic colors.
- Labels are text nodes, not HTML. Colors are restricted to RGB hex strings.
  White/black swatches have a border, labels wrap, and the layout adapts to mobile.
- The original JSON remains downloadable. Missing/unavailable legends do not
  hide the CFG, snapshot, numerical result, or annotations.

## Verification boundaries

Authored CLI/DOM fixtures prove validation, preservation, and presentation behavior;
they are not measurements or proof of a real GUI capture. Separate actual GUI
clicks verified a categorical timeline capture and a histogram gradient/control
capture, including independent CLI read-back, matching colors/labels, CFG/PNG/raw
JSON checksums, and numerical values. The updated GUI was installed in the private
prefix. See [verification notes](VERIFICATION.md) and
`build-custom/legend-verification/native-gui-f1f3xtro/acceptance.json`.
