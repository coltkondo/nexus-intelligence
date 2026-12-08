# Aviation weather fixture

`aviation_weather.json` is an unchanged three-record excerpt of genuine public
Aviation Weather Center responses captured on December 7, 2026:

- `metar` contains the KDCA and KIAD observations returned by
  `https://aviationweather.gov/api/data/metar?ids=KDCA,KIAD&format=json&hours=1`.
- `taf` contains the KATL terminal aerodrome forecast returned by
  `https://aviationweather.gov/api/data/taf?ids=KATL&format=json`.

It is used only to test normalization, interpretation and persistence
selection. Tests that need corrections, calm or variable winds, or partial
station coverage derive explicit synthetic records and label them as such. The
automated suite never contacts the provider.
