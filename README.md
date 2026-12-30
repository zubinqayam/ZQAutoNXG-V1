# ZQAutoNXG

**Everyday automations that anyone can set up. Powered by ZQ AI LOGIC™**

ZQAutoNXG does repeating work on your own computer: it watches websites, reads
spreadsheets, warns you before dates expire, collects enquiries in a list and
reminds you of things, at the times you choose. You set it up by picking from
ready-made automations or by adding steps one after the other. There is no code
to write, no account to open and nothing to pay.

![The home page, with a box to say what you would like done, two automations and the ready-made ones](docs/images/home.png)

## Start it on Windows

1. Press the green **Code** button on this page, then **Download ZIP**.
2. Right-click the ZIP file, choose **Extract All**, and open the new folder.
3. Double-click **Start ZQAutoNXG**.

The first start takes a few minutes, because it fetches the parts it needs. After
that it opens in your browser in a few seconds. If Python is missing on your
computer, the starter says so and opens the page where you can get it for free.

Windows may warn you about a file from the internet. Choose **More info**, then
**Run anyway**, if you downloaded it from this page.

Keep the black window open while you want automations to run. Close it to stop.

**On a Mac or Linux:** open a terminal in the folder and run `python3 start.py`.
It needs Python 3.11 or newer.

## What it can do

| Ready-made automation | Good for |
|---|---|
| Tell me if my website stops working | Anyone with a website or an online shop |
| Warn me before things expire | Licences, medical checks, contracts, visas |
| Tell me when a web page changes | Prices, tenders, job pages, notices |
| Add up a spreadsheet as soon as it arrives | Expenses, sales sheets, timesheets |
| Send me the news I care about | Keeping up with a topic or a competitor |
| Collect enquiries in one list | Website forms and other apps |
| Remind me regularly | Weekly reports, payments, calls |
| Make a weekly file from a saved list | Handing a tidy file to someone else |

You can change any of them, or build your own.

- **What can start one:** you press Run, a set time comes, a new file appears in
  the files folder, or something is sent to its private link.
- **What it can do then:** check a website, notice when a page changes, read news
  feeds, web pages and spreadsheets (Excel and CSV), send a web request, carry on
  only if something is true, do a sum, write a text, wait, show you a message, send
  email from your own account, post to Slack, Microsoft Teams, Google Chat or
  Discord, add to a saved list, and make a file.
- **Practice runs** go through every step and show what would happen, without
  sending or saving anything.
- **Every run is written down**, step by step, with what came out and, when
  something fails, what to do about it.
- **Copy, send, read aloud:** every result has these three buttons. Reading aloud
  uses the voice that is built into your device. No voice service is involved.

## Your data stays with you

Everything is kept in the folder `ZQAutoNXG` in your user folder: a database file
and a `files` folder. To make a backup, close the app and copy that folder. The app
opens only the addresses that you put in your automations, and it has no
advertising, no tracking and no AI service.

If you add email, its password is stored in that folder so that automations can
use it. Use an app password from your mail provider, never your main one, and don't
share the folder.

Without an access code the app answers only the computer it runs on. To use it from
other devices, see [running it on a server](docs/DEPLOYMENT.md).

## What it does not do

- It runs only while it is open. If an automation was due while the app was closed,
  it can run when you open the app again.
- When you type what you would like done, your words are matched to a ready-made
  automation. No AI reads them, so plain words work best.
- It is for one person or one small team that shares an access code. It has no
  separate users.
- The page on Vercel is only an introduction. It cannot run automations or keep data.

## For developers

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
python -m zqautonxg
```

- [How it is built](docs/ARCHITECTURE.md)
- [API](docs/API_REFERENCE.md), also at `/docs` while the app runs
- [Running it on a server](docs/DEPLOYMENT.md)
- [Contributing](docs/CONTRIBUTING.md)
- [What changed](docs/CHANGELOG.md)

## Licence and contact

Copyright © 2025 Zubin Qayam. Licensed under the [Apache License 2.0](LICENSE).

**ZQ AI LOGIC™** and **ZQAutoNXG** are trademarks of Zubin Qayam. Using them needs
explicit permission.

For commercial licensing and support: zubin.qayam@outlook.com
