# Bible Study — one-file Community Cloud edition

All Python code is combined into **app.py**. It is ordinary editable Python
organized into named sections, not an encoded script. The public Scripture,
reference data, CSS and source notices are in a single adjacent archive,
**bible_data.zip**, which the app verifies and extracts automatically into a
temporary read-only-resource directory.

This is the consolidated publication version of Phase 5.5, with Phase 6
intentionally deferred. The Bible reader, five translations, search,
comparison, guided studies, original-language word study, maps, timeline,
topics, people, audio, devotionals, prayer journal, reading plans, Scripture
memory, notebook, reading preferences and guest backup export are retained.

## Seven files to upload

| File | Purpose |
|---|---|
| app.py | All Python app code |
| bible_data.zip | Complete public Bible and reference resources, CSS and source notices |
| requirements.txt | Pinned Python dependencies |
| packages.txt | FFmpeg for Linux audio narration |
| README.md | This guide |
| .gitignore | Prevents accidental Git commits of personal data and secrets |
| .streamlit/config.toml | Theme and safe Streamlit settings |

**Do not unzip bible_data.zip.** The outer delivery ZIP is the one you
extract. All seven files can be uploaded to one repository, with app.py and
bible_data.zip beside each other at its root.

## Try locally (guest mode)

Use Python 3.12 for the tested deployment target:

```powershell
py -m pip install -r requirements.txt
py -m streamlit run app.py
```

The private Phase 5.5 Windows installation is unchanged. Continue to use it
for your permanent personal library; this publication edition is a guest demo.

## Deploy to Streamlit Community Cloud

1. Extract the outer delivery ZIP.
2. Create or update a GitHub repository and upload the seven extracted files
   at the root, retaining the .streamlit folder. In particular, do not
   upload the outer release ZIP instead of the source files.
3. Open https://share.streamlit.io/ and select **Create app**.
4. Select your repository and actual branch (commonly main).
5. Set the main file path to **app.py**.
6. In Advanced settings select Python **3.12**, then deploy. No secrets or
   API keys are required.

GitHub's browser uploader accepts the individual files; the largest is the
~21 MiB data archive. If the browser hides dotfiles, use Git or GitHub Desktop
to commit the complete extracted folder. The Streamlit configuration file
must stay in the .streamlit folder.

Official deployment guide:
https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy

## Public data and privacy

- Each active visitor uses a separate temporary guest SQLite database on the
  app host. The public entrypoint does not open the private Windows database.
  Guest data may be lost after a disconnect, refresh, sleep or redeployment.
  Do not enter sensitive personal information: the service is not an
  end-to-end encrypted private journal.
- In **Saved → Backups**, visitors can prepare/download a portable SQLite
  snapshot and clear their own session. The published edition deliberately
  does not have permanent cloud accounts, server-based automatic history
  backups, or database upload/restore. Use the separate personal Phase 5.5
  edition for durable local storage and recovery.
- Biblical text, search, word study and exploration use the bundled resources.
  Historical commentary and cross-references depend on online services.
  Linux audio uses FFmpeg with Flite; computers pronounce Bible names
  imperfectly. In guest mode, narration is limited to shorter passages.
- The full data attributions are included inside bible_data.zip:
  SCRIPTURE_SOURCES.md, WORD_STUDY_SOURCES.md, EXPLORATION_SOURCES.md and
  source manifests. Scripture editions are identified in their original
  metadata; original-language tags from STEP Bible are CC BY 4.0; the
  historical Strong's entries are public domain; geography uses attributed
  OpenBible.info coordinates and Natural Earth public-domain vector layers.
  These terms apply to the relevant source materials. No new software license
  has been assigned to the original app code; the repository owner can
  choose one.

## Editing the combined file

Search app.py for the section titles to find the part of the app you want to
change. Public, read-only resources are loaded once per server process,
while personal state stays inside each guest session.

This slim package is intended to make **publishing** easy. For substantial
future development, the original modular release is easier to maintain and
includes the full historical test suite. The data archive is intentionally
kept separate rather than embedding 21 MiB of unreadable binary data in
Python source.

### Verification

All seven release-specific local integration tests passed, covering bundled data integrity, guest privacy, reading settings, search and word study, exploration, reading plans, memorization, notebooks, and Bible resources. This package has not yet been deployed to Community Cloud.
