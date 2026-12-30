# Run your own server

The server does the checking. Pick one way to run it. Hosting it online costs money, and running it at home is free.

| | Cost | Works away from home |
|---|---|---|
| [Your computer](#on-your-computer) | Free | No |
| [Railway](#on-railway) | From $5 a month, billed by use | Yes |
| [Render](#on-render) | $25 a month for the 2 GB plan | Yes |

Prices are from December 2026. Loupe uses about 0.6 GB of memory, so free plans with 512 MB are too small.

## The access key

A server on the internet should have an **access key**, a password that you choose. Without it, strangers could use your server and
run up your bill. Use at least 12 characters and no spaces, and keep it private. You type it once on each phone or browser.

## On your computer

With [Docker](https://www.docker.com/products/docker-desktop/):

```bash
git clone https://github.com/D-money113/loupe.git && cd loupe
docker build -t loupe .
docker run --rm -p 8000:8000 loupe
```

Without Docker, using Python 3.10 or newer:

```bash
cd loupe/backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
```

Open http://localhost:8000. The first start downloads the detection models, about 170 MB.

**To reach it from your phone** on the same Wi-Fi, use `http://` followed by your computer's local address and `:8000`, such as
`http://192.168.1.20:8000`. Your computer's firewall may ask you to allow it.

## On Railway

1. Press **Fork** at the top of this repository, so you have your own copy.
2. Sign up at [railway.com](https://railway.com) and choose the Hobby plan.
3. Create a new project, choose to deploy from a GitHub repository, and pick your fork. If Railway asks for GitHub access, you can
   allow only that one repository.
4. Open the service, go to **Variables**, and add:

   | Name | Value |
   |---|---|
   | `ACCESS_KEY` | the key you made up |
   | `REQUIRE_KEY` | `true` |
   | `TRUSTED_PROXY_HOPS` | `1` |
   | `PORT` | `8000` |

5. In the service's settings, find **Networking** and generate a domain for port `8000`. That is your server address.
6. Choose a region near you in the settings, and apply the changes if Railway asks.

## On Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/D-money113/loupe)

Render makes up an access key for you. After deploying, find it under **Environment** as `ACCESS_KEY`. Your address is at the top of
the service page. This setup file has not been tested on Render yet, so please open an issue if something goes wrong.

## Check that it works

Open your server's address followed by `/api/health`. You should see `"models":"ready"`. Then open the address itself, enter your
key, and check a photo.

| Problem | Fix |
|---|---|
| `"models":"loading"` | Wait a minute and reload |
| `"models":"unavailable"` | Read the reason after `problems`. The server must be able to reach huggingface.co |
| "This server has no access key yet" | `ACCESS_KEY` is missing or shorter than 12 characters |
| The server stops during checks | It ran out of memory. Use a plan with at least 1 GB |
| YouTube, TikTok or Instagram links fail | These sites often block servers. Upload the file, or use the phone app on the playing video |

Next: [Android](android.md) or [iPhone](iphone.md). All settings are in [`.env.example`](../.env.example).
