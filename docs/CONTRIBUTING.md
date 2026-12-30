# Contributing

Thank you for helping. Please be kind and constructive.

## Set up

```bash
git clone https://github.com/zubinqayam/ZQAutoNXG-V1.git
cd ZQAutoNXG-V1
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
ZQ_DATA_DIR=/tmp/zq python -m zqautonxg              # a trial copy with its own data
```

## Before you open a pull request

- Work on a branch such as `feature/...` or `fix/...`.
- Read [how it is built](ARCHITECTURE.md), above all the rules the code keeps.
- Add a test for what you changed. Tests run the real app and a real small website, so
  use those rather than pretending.
- Never show something that did not happen. A feature that is not finished stays out.
- Write for people who don't work with computers: short, everyday words.
- Any page that shows a result has Copy, Send and Read aloud. Reading aloud uses the
  device's own voice, never a paid voice service.
- Try your change in light and dark, and at the width of a phone.
- Keep the copyright and licence lines at the top of source files.
- Never commit a password, key or `.env` file.
- Avoid file names that Windows can't use, such as names with `*`, `?` or `:`.

By contributing you agree that your work is licensed under the Apache License 2.0.
