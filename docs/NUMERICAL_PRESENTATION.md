# Numerical presentation in the browser

The browser formats **display text only**. The numerical contract in
[NUMERICAL_CONTRACT.md](NUMERICAL_CONTRACT.md) remains authoritative: parsed
values, `value_text` / `value_texts`, original assets, exports, metadata form
values, and stored revisions are not rounded or rewritten.

## Rules

- Percentages are recognized only from the effective explicit unit: `%`,
  `percent`, `percentage`, or `pct` (case-insensitive, surrounding whitespace
  ignored). View unit overrides take precedence over numerical-result units.
  Metric names, statistic names, labels, IDs, and column names do **not** establish
  percentage semantics. `ratio`, `percentile`, and `% Time` are not unit aliases.
- Percentage values are already in percentage points. `0.123456 %` displays as
  `0.12 %`, not `12.35 %`. No fraction-to-percent conversion is performed.
- Percentages use at most two fractional decimal places, without trailing zero
  padding. A nonzero magnitude below `0.005` uses scientific notation with at
  most two mantissa decimals instead of becoming zero: `0.000000123456 %` becomes
  `1.23e-7 %`. Rounding uses decimal exponent shifting to avoid the common
  `1.005` → `1.00` binary-rounding artifact.
- Other nonintegral measurements use about six significant digits, without
  trailing zero padding. Scientific notation keeps tiny nonzero values visible.
  Examples: `1.234567891` → `1.23457`, `-12.3456789` → `-12.3457`, and
  `0.00000000000123456789` → `1.23457e-12`.
- Integral measurements are not rounded to six digits. Exact numeric spellings
  take precedence over JavaScript's lossy wide-integer parsing. For example,
  `9007199254740993` stays `9007199254740993`; fixed `.000…` padding can be
  omitted. Generic integral exponent spellings remain exact. Percentage
  integers are expanded without fractional padding, preserving their digits.
  Expansion is bounded for pathological legacy exponent spellings.
- Missing values display `—`. Nonfinite cells retain their original spelling
  (`nan`, `inf`, etc.), or the JavaScript spelling when no raw text exists.
  They do not become zero. Unknown/non-numeric raw tokens remain literal.
  A legacy raw nonzero token below JavaScript Number's range remains literal,
  rather than being displayed as zero.
- Category labels, interval labels, row labels, experiment labels, IDs, legend
  codes/labels/bounds, and raw provenance JSON remain unchanged. CFG time-range
  presentation retains its separately documented duration/unit behavior.

## Surfaces and exact access

`numericText` and `numericElement` in `web/index.html` provide the shared policy.
Categorical table cells, scalar results, scalar comparison values, and expanded
evidence-preview scalar badges use it. These DOM elements retain the exact
original spelling in a hover `title` and accessible `aria-label`, including the
unit. The accessible label identifies the exact value explicitly.

Distribution axis tick text uses the same unit-aware policy. Bar geometry still
uses the unrounded numeric values; bar tooltips and focusable accessible labels
retain the original measured value. Interval labels are never parsed or rounded.
Missing/nonfinite distribution cells have no bar and retain the existing warning.
Original-data links and collapsed provenance remain available.

## Verification

Run from the repository root:

```sh
python -m unittest discover -s tests -p 'test_numeric_precision*.py'
python -m unittest discover -s tests -p 'test_*ui*.py'
```

`test_numeric_precision_ui.py` executes the production JavaScript renderers under
the project's Node DOM harness. It covers zero, negative, tiny/subnormal, huge,
wide integral, nonfinite, and missing values; percentage aliases and non-aliases;
scalar/comparison/preview/distribution consistency; raw-object preservation; and
exact tooltip/accessibility text.

`test_numeric_precision_browser.py` additionally executes the production script
and HTML in real headless Chromium, inspecting actual DOM/SVG nodes on the same
surfaces. It uses an isolated temporary browser profile and skips if no Chromium
executable is installed. Fixtures are authored test data, not claims of measured
Paraver capture results. No backend or build-system changes are required.
