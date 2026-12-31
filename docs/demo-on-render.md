# The demo on Render

The public demo runs on [Render](https://render.com)'s free tier. Its settings are in [`render.yaml`](../render.yaml); the steps below need the repo owner.

## Set it up

`render.yaml` must be on `main` first.

1. Sign up at https://dashboard.render.com with your GitHub account. Choose the free plan if asked.
2. Choose **New > Blueprint** (Render's word for a settings file in a repo).
3. Next to `ResumeBuilder`, choose **Connect**. If it isn't listed, give Render access to that one repo when GitHub asks.
4. Name the Blueprint `resumebuilder-demo` and keep the branch as `main`.
5. Check that Render lists one free web service, `resumebuilder-demo`, then choose **Deploy Blueprint**. If anything asks for an API key, stop: the demo needs none.
6. Wait for the service to say **Live**, then open the address shown at the top of its page.
7. If the address isn't `https://resumebuilder-demo.onrender.com`, because the name was taken, correct the link in the README.

## Check it

On the live site, in an ordinary browser window:

- [ ] The address starts with `https://`, and so does the page after typing it with `http://`.
- [ ] In the developer tools (F12), under **Application > Cookies**, `resumebuilder_demo` has **Secure** ticked.
- [ ] Under **Network**, the page's response headers include `x-robots-tag: noindex`.
- [ ] At wide, medium and phone widths: the seven steps, Match, Reword, the sample import, a Career Record edit, **Start over** and the .docx download.
- [ ] Leave a page open for at least 20 minutes, with no other visits. Then change something on it: after the wait you get a fresh copy and a note saying so. Do it again, and this time open the address in a new private window.
- [ ] In Render, the service's **Environment** page has only `PYTHON_VERSION` and `RESUMEBUILDER_DEMO`.
- [ ] The service's **Settings** page has **Auto-Deploy** set to **After CI Checks Pass**. This is what stops a merge whose check failed from going live.
- [ ] After the next merge to `main`, the service's **Events** page shows a deploy that began after the Tests check passed.

## How it updates

Render deploys a merge to `main` once the Tests check on it passes. If the check fails, the running version stays up. Each deploy or restart deletes every visitor's copy, as does the server sleeping after 15 minutes without a visit.

A change to `render.yaml` itself is different: Render applies it when it reaches `main`, which can start a deploy without waiting for the check. Make such changes in a PR, and merge only once its check has passed.

To take the demo down, open the service's **Settings** in Render and choose **Suspend** or **Delete**.
