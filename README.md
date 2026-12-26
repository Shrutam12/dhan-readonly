# dhan-readonly

Small command-line tools for the [DhanHQ v2 API](https://docs.dhanhq.co), written with only the
Python standard library.

- **`dhan-login`**: gets an access token and caches it until shortly before it expires
- **`dhan-holdings`**: shows your demat holdings with profit and loss
- **`dhan-scan`**: lists NSE F&O stocks where Open = High or Open = Low

**Read-only:** there is no code here that places, changes or cancels orders.

This is an unofficial project. It is not made or endorsed by Dhan.

## Install

Needs Python 3.10 or newer. From a copy of this repository:

```
pip install .
```

## Set up

Copy `.env.example` to `.env` and fill in `DHAN_CLIENT_ID` and **one** login method:

| Method | Values needed | Notes |
|---|---|---|
| TOTP | `DHAN_PIN`, `DHAN_TOTP_SECRET` | Fully automatic, no browser |
| Pasted token | `DHAN_ACCESS_TOKEN` | You replace it every 24 hours |
| API key | `DHAN_API_KEY`, `DHAN_API_SECRET`, `DHAN_REDIRECT_URL` | Opens a browser login |

The tools read `.env` from the folder you run them in. Set `DHAN_HOME` to use another folder.

## Use

```
dhan-login               # log in if needed, then check the token
dhan-holdings
dhan-scan                # exact match
dhan-scan --tol 0.05     # allow a 0.05% difference
```

In your own script:

```python
from dhan_readonly import get_access_token, get_client_id

token = get_access_token()
```

## Good to know

- `dhan-scan` needs an active Dhan **Data API** plan.
- In our testing, Dhan kept one active token per account: logging in on a second machine
  made the first machine's token invalid.
- The API key browser login has not been confirmed end to end. TOTP login has.
- The scanner is a filter, not trading advice.

## Security

`.env` and `.dhan_token.json` give access to your trading account. Both are in `.gitignore`.
Never share them or commit them. The TOTP secret and PIN together allow a full login, so
use that method only on a computer you trust.

## Tests

```
python -m unittest discover -s tests
```

The tests use no network and no Dhan account.

## License

MIT
