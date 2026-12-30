# Publishing the Windows app

GitHub builds the installer for you. You need a GitHub account and Git for Windows.
The repository must be **public**, or other people's apps cannot download updates.

## Once
1. Create an empty public repository.
2. In `journal/version.py` set `UPDATE_REPO = "your-name/your-repo"`.
3. In Git Bash, inside this folder: `python tools/make_key.py`.
4. On GitHub: Settings > Secrets and variables > Actions > New secret, named
   `UPDATE_PRIVATE_KEY`; paste the whole contents of `update-private-key.pem`.
5. Back up that .pem file somewhere private. If you lose it, installed copies can no longer update.
6. Push the code:

        git init -b main
        git add .
        git commit -m "Trading journal 1.0.0"
        git remote add origin https://github.com/your-name/your-repo.git
        git push -u origin main

## Every release
1. Raise `VERSION` in `journal/version.py` (for example 1.0.1) and commit.
2. `git tag v1.0.1` then `git push origin main v1.0.1`.
3. Watch the Actions tab. When it is green, the release has `TradingJournalSetup.exe`.
4. Share the link `https://github.com/your-name/your-repo/releases/latest`.

Install an older release and check that it updates to the new one before telling people.

## What users see
- A per-user installer (no admin rights). Their data lives in `%LOCALAPPDATA%\TradingJournal`
  and survives updates and uninstalling.
- The app checks for updates when it starts, and asks before installing. It backs up the database first.
- **"Windows protected your PC"** appears because the installer has no code-signing certificate.
  Users choose More info > Run anyway. A paid certificate reduces this. Your update signature
  is a separate thing and does not remove the warning.

## Before sharing
- Add a LICENSE file saying what others may do with the code.
- Tell users it is a record-keeping tool, not financial advice, and that prop firm figures are estimates.
- Each user's data stays on their own computer. You receive nothing, so you cannot recover it for them.
- Protect your GitHub account with two-factor sign-in: whoever controls it can run the build that signs updates.

## Moving data from the script version
Close both, then copy `data\journal.db` and `data\token.txt` into `%LOCALAPPDATA%\TradingJournal`.
