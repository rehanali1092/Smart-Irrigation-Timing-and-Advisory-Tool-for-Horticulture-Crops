# Agronomist verification

Entries marked `verify: true` are prototype assumptions.

- Citrus root depth is 0.6 m and allowable depletion is 0.50. Young, medium and mature orchards map to canopy fractions of 0.20, 0.50 and 0.70, with corresponding single Kc values of 0.45, 0.60 and 0.65. These are FAO-56 Table 12 midseason values for citrus without active ground cover. Confirm orchard age mapping, seasonal applicability and local adjustments. [FAO-56 Chapter 6](https://www.fao.org/4/x0490e/x0490e0b.htm)
- Volumetric field capacity / wilting point defaults are sand 0.12 / 0.045, sandy loam 0.15 / 0.065, loam 0.25 / 0.12, clay loam 0.335 / 0.205 and clay 0.36 / 0.22.
- Application efficiency defaults are flood 0.60, sprinkler 0.75 and drip 0.90.
- DEMO DATA policy placeholders: rain delay requires more than 5 mm of effective rainfall over two forecast days and is allowed once per irrigation cycle. A forecast Tmax above 40 °C raises a heat alert and applies a 0.80 multiplier to RAW for the irrigation trigger. The demo stress boundary is RAW plus 10% of TAW, capped at TAW. Confirm all these settings with the agronomist.

The advisory uses daily effective rainfall supplied by the caller. It checks stress across the full delay window without crediting rain for that safety check because daily totals do not establish rainfall timing. The caller carries the returned delay count per field and resets it after a logged irrigation. Forecast timing is unavailable if the trigger is beyond the forecast horizon or the advice is to wait for rain.
