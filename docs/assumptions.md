# Agronomist verification

Entries marked `verify: true` are prototype assumptions.

- Citrus root depth is 0.6 m and allowable depletion is 0.50. Young, medium and mature orchards map to canopy fractions of 0.20, 0.50 and 0.70, with corresponding single Kc values of 0.45, 0.60 and 0.65. These are FAO-56 Table 12 midseason values for citrus without active ground cover. Confirm orchard age mapping, seasonal applicability and local adjustments. [FAO-56 Chapter 6](https://www.fao.org/4/x0490e/x0490e0b.htm)
- Volumetric field capacity / wilting point defaults are sand 0.12 / 0.045, sandy loam 0.15 / 0.065, loam 0.25 / 0.12, clay loam 0.335 / 0.205 and clay 0.36 / 0.22.
- Application efficiency defaults are flood 0.60, sprinkler 0.75 and drip 0.90.
- DEMO DATA policy placeholders: rain delay requires more than 5 mm of effective rainfall over two forecast days and is allowed once per irrigation cycle. A forecast Tmax above 40 °C raises a heat alert and applies a 0.80 multiplier to RAW for the irrigation trigger. The demo stress boundary is RAW plus 10% of TAW, capped at TAW. Confirm all these settings with the agronomist.

The advisory uses daily effective rainfall supplied by the caller. It checks stress across the full delay window without crediting rain for that safety check because daily totals do not establish rainfall timing. The caller carries the returned delay count per field and resets it after a logged irrigation. Forecast timing is unavailable if the trigger is beyond the forecast horizon or the advice is to wait for rain.

- DEMO DATA simulator defaults: sandy, loam and clay reuse the soil library. Initial depletion is 40% of TAW, ET0 is 5 mm/day, air and soil temperatures are 30 °C and 27 °C, and humidity is 55%. Jitter amplitudes are 0.3 °C, 1 humidity percentage point and 0.002 volumetric moisture. The depth offset is ±0.003, the injected spike is 0.12 and the sampling interval is 15 minutes. Confirm model assumptions with the agronomist.
- Quality defaults: a 45-minute stale limit and a 0.08 moisture jump limit per depth between nearby readings. A logged wetting event can bypass the jump check. Range limits are 0–1 for moisture, 0–100% for humidity, −20–70 °C for soil and −20–65 °C for air. Confirm against the eventual sensor specifications and local conditions. The two depths are averaged equally when the reading passes checks.
- Weather uses a DEMO DATA effective rainfall fraction of 0.80 for rain plus showers. Confirm with the agronomist before relying on live forecasts. Forecast dates are local to the field. The live cache is in memory and refreshes after 30 minutes.
- Seeded orchards are DEMO DATA and use 1 acre and a 20 L/s discharge for runtime estimates. Verify both for real fields. The seed generates 30 days of history.
