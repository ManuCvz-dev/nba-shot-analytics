# NBA Shot Analytics

Production source for V6.23 with corrected V6.24 QA. Interactive historical shot charts, player comparisons and retrospective shot-make estimates. Three-point estimates have weak individual-shot discrimination.

## Run
Use Python 3.10+ in a virtual environment. Copy the existing migrated `shots.sqlite` and recommended `history_summary_v6184.sqlite` into this directory. Do not commit databases. The source archive does not contain shot data.

```sh
python -m pip install -r requirements.txt
python -W error::RuntimeWarning qa_v624_fixed.py
python -m streamlit run app.py
```

The historical summary is optional with a raw-query fallback. Experimental feature databases are not used by the active dashboard; the standalone historical parity test requires its experimental database. Data redistribution rights and hosting capacity must be verified before public deployment.
