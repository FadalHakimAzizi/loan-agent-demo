# Quickstart: Officer Console

Needs the setup of feature 001 and officer keys in `.env` (`OFFICER_KEYS`). A Groq key is optional:
without it every application is referred to a human.

```bash
uv run alembic upgrade head
uv run fastapi dev app/main.py
```

1. Open `http://127.0.0.1:8000`. Pick "Riwayat kredit baik" and send the form. The confirmation shows a
   reference and a link to the status page.
2. Open `/konsol`. The sign-in page appears. Sign in as `officer-a`.
3. Filter by "Menunggu persetujuan" and open the application. Check the recommendation, rules, trace, and
   history. An application that is still being reviewed refreshes by itself.
4. Approve it. When the page warns about a policy exception, first try without a note: an error appears and
   the status stays.
5. The page now says that another officer must disburse. Sign out, sign in as `officer-b`, and press
   "Cairkan" several times. One reference appears.
6. Send an application with the purpose `<script>alert(1)</script><b>tebal</b>`. The console shows it as text.

Automatic checks: `uv run pytest tests/web`.
