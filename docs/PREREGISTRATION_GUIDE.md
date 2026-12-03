# Pre-Registration Timestamping Guide

> **Deadline: before Monday 7 December 2026, 09:15 IST** (= 03:45 UTC on 7 December =
> 22:45 EST on Sunday 6 December). That is the open of the first NSE session under the
> revised closing schedule, Regime A′ in the A–B–A design. The file must be provably public
> or provably fixed **before** that moment. Give yourself margin: aim to finish Options A and
> B by **Friday 4 December**.

## What is being timestamped

| | |
|---|---|
| File | [`docs/paper/preregistration_2026-12-07.md`](paper/preregistration_2026-12-07.md) |
| SHA-256 | `3526920db101b391b8784c617b95cf6176f1f8ecf89e4adcefb14a0e1821dacf` |
| Hash file | [`docs/paper/preregistration_2026-12-07.sha256`](paper/preregistration_2026-12-07.sha256) (bare filename; `sha256sum -c` from `docs/paper/`) |
| Freeze date stated in the file | 2026-11-26 |

> **Provenance.** `docs/paper/preregistration_2026-12-07.md` is preserved byte-for-byte from the pre-publication development repository, where the package was named `src/traderjev/` and the C++ library `tjengine`.
> Both were later renamed to `src/edge_vs_cost/` and `evcengine` for public release; the frozen file still uses the old names so that its SHA-256 digest remains verifiable.

**Do not edit the file.** Changing a single byte, including line endings, invalidates the
published hash. `.gitattributes` marks both files `-text`, so Git never converts their line
endings. Before every upload, check the bytes:

```bash
cd docs/paper && sha256sum -c preregistration_2026-12-07.sha256      # must print: OK
```

```powershell
# Windows PowerShell
(Get-FileHash docs\paper\preregistration_2026-12-07.md -Algorithm SHA256).Hash.ToLower()
```

**What a timestamp made now proves.** An external timestamp made between 3 and 6 December
proves the file existed, byte-for-byte, **before Regime A′ data existed**. That is the
property a prospective test needs. It does *not* independently prove the 2026-11-26 freeze
date written inside the file. That date and the commit hashes the file cites (`585b461`,
`1a238ff`) refer to the original development repository, and Git commit dates are not
trusted timestamps. Say this plainly in the paper and in any registration form. Do not
claim the external timestamp dates from 26 November.

Do all three options. They are cheap and complementary. A is the venue referees recognise.
B is a cryptographic proof that needs no trusted third party. C gives a citable DOI and a
public preprint.

---

## Option A: OSF Registries (primary, academic standard)

OSF registrations are frozen, time-stamped, publicly archived and DOI-bearing. They are the
standard pre-registration venue in economics and finance.

1. **Create an account** at <https://osf.io> (free; ORCID login works).
2. **Create a project:** *My Projects → Create new project*. Title:
   *"A–B–A Test of the Closing-Window Reversal Effect under NSE's 7 December 2026 CAS Revision"*.
3. **Upload the files** to the project's *OSF Storage*:
   - `preregistration_2026-12-07.md`
   - `preregistration_2026-12-07.sha256`
   - optionally a PDF render of the same text for human readers (the `.md` stays the
     authoritative, hashed artifact).
4. After uploading, open the `.md` file in OSF and compare the **SHA-256** in its file
   details panel (OSF shows MD5 and SHA-256 for stored files) against
   `3526920d…1dacf`.
5. **Register:** project page → *Registrations* tab → *New registration* → template
   **"Open-Ended Registration"**.
   - In the summary field, paste a short abstract and this sentence:
     *"The frozen pre-registration is the attached file preregistration_2026-12-07.md,
     SHA-256 3526920db101b391b8784c617b95cf6176f1f8ecf89e4adcefb14a0e1821dacf. Regime A′
     begins with the NSE session of 2026-12-07; no Regime A′ data existed at the time of
     registration."*
   - Attach the uploaded files to the registration.
   - Category: *Analysis plan* / *Pre-registration*. Licence: CC BY 4.0.
6. **Embargo choice:**
   - *Make public immediately* (recommended). Visibility before the event is the point.
   - *Embargo* (up to 4 years) is possible if you need anonymity for review. The
     registration timestamp is still fixed at submission. See the double-blind section.
7. **Submit.** OSF may hold a new registration for up to **48 hours** for admin approval
   before it is finalised, which is why Friday 4 December is the target. Approve it from
   the confirmation email to finalise it at once.
8. Record the registration URL and DOI (`10.17605/OSF.IO/XXXXX`) and add them to:
   - `README.md` (pre-registration section);
   - `docs/paper/main.tex`. The `\section*{Reproducibility}` paragraph already names the
     file and its hash, so add the DOI there in the next manuscript revision.

---

## Option B: OpenTimestamps (cryptographic, no account)

[OpenTimestamps](https://opentimestamps.org) commits the file's SHA-256 into the Bitcoin
blockchain through free public calendar servers. The resulting `.ots` proof can be checked
by anyone, forever, with no trust in the author or any institution.

```bash
# 1. Install the client (Python 3)
uv tool install opentimestamps-client        # or: pip install opentimestamps-client

# 2. Verify the bytes, then stamp (writes preregistration_2026-12-07.md.ots)
cd docs/paper
sha256sum -c preregistration_2026-12-07.sha256
ots stamp preregistration_2026-12-07.md

# 3. A few hours later (Bitcoin confirmation), upgrade the proof to a full attestation
ots upgrade preregistration_2026-12-07.md.ots

# 4. Inspect / verify
ots info   preregistration_2026-12-07.md.ots
ots verify preregistration_2026-12-07.md.ots   # full local verification needs a Bitcoin Core node;
                                               # otherwise drag both files onto https://opentimestamps.org
```

- `ots stamp` returns at once with **pending** attestations from several calendar servers.
  Those already prove submission time to the calendars. The Bitcoin attestation usually
  completes within a few hours.
- **Stamp by Saturday 5 December at the latest**, so the Bitcoin block attestation is
  certain to land before 7 December 09:15 IST, then run `ots upgrade`.
- Commit the upgraded `docs/paper/preregistration_2026-12-07.md.ots` to the repository and
  upload it to the OSF project as well. The `.ots` file is a new file, so the `.md` and its
  hash stay untouched.
- Web alternative, no install: drag `preregistration_2026-12-07.md` onto
  <https://opentimestamps.org>. Hashing happens in the browser, and the file never leaves
  your machine. Download the `.ots`.

---

## Option C: Archival DOI and preprint (GitHub Release → Zenodo; arXiv; SSRN)

### C1. GitHub Release `v1.0.0` → Zenodo DOI

1. Make <https://github.com/aakar-mutha/edge-vs-cost> **public**, after
   the secret scan in CI passes and you confirm no `data/` or `.env` is tracked.
2. Sign in to <https://zenodo.org> with GitHub. Under *Account → GitHub*, flip the toggle
   for `aakar-mutha/edge-vs-cost`.
3. `CITATION.cff` and `.zenodo.json` (title, creator, licence, keywords) are already in the
   repository root, so Zenodo's metadata is right the first time. Check them before releasing.
4. Tag and release:

   ```bash
   git tag -a v1.0.0 -m "Replication package + pre-registration (frozen 2026-11-26)"
   git push origin v1.0.0
   gh release create v1.0.0 --title "v1.0.0: replication package and pre-registration" \
     --notes "Pre-registration SHA-256: 3526920db101b391b8784c617b95cf6176f1f8ecf89e4adcefb14a0e1821dacf"
   ```

5. Zenodo archives the release tarball within minutes and mints a **version DOI** plus a
   **concept DOI** (all versions). Put the concept DOI in the README badge (replace
   `zenodo.XXXXXXX`) and in the paper's `\thanks` footnote.

### C2. arXiv preprint

- Category: primary **`q-fin.TR`** (Trading and Market Microstructure), cross-list
  **`q-fin.ST`** (Statistical Finance). First-time submitters to `q-fin` may need an
  **endorsement**; request one early.
- Put the pre-registration in the submission as an **ancillary file**:
  `anc/preregistration_2026-12-07.md` and `anc/preregistration_2026-12-07.sha256`.
  arXiv then archives the exact bytes with a public timestamp.
- **Timing.** arXiv's daily cutoff is 14:00 US Eastern. Announcements go out at 20:00
  Eastern, Sunday to Thursday.
  - Submitting by **Friday 4 Dec, 14:00 EST** (= Saturday 5 Dec, 00:30 IST) means
    announcement on **Sunday 6 Dec, 20:00 EST** (= Monday 7 Dec, 06:30 IST). That is before
    the deadline, but only if moderation does not hold the paper.
  - Submitting by **Thursday 3 Dec, 14:00 EST** gives a safer margin.
  - Treat arXiv as a complement to A and B, not a substitute, because moderation holds are
    outside your control.

### C3. SSRN

- Submit via <https://hq.ssrn.com> (Financial Economics Network → *Capital Markets: Market
  Microstructure* and *Econometric Modeling: Capital Markets*), attaching the PDF with the
  pre-registration as an appendix or a separate upload.
- SSRN review can take several business days before the paper is public, so it does not
  count toward the 7 December deadline. Its value is reach among finance readers.

---

## Double-blind journal submission

Many finance journals review double-blind. Blind the **links**; do not edit the hashed
pre-registration. The `.md` file contains no author name, e-mail or GitHub handle (checked
2026-12-03). It does cite commit hashes and the manuscript title, which are not identifying
on their own.

### Option 1: Anonymous GitHub (preferred)

1. Go to <https://anonymous.4open.science>, sign in with GitHub, choose
   *Anonymize a repository*, and point it at
   `https://github.com/aakar-mutha/edge-vs-cost`. If the repository is
   still private, check that the service currently supports private repositories;
   otherwise use Option 2.
2. **Terms to redact** (one per line): `Aakar`, `Mutha`, `aakar-mutha`, your e-mail address,
   and any Zenodo/OSF DOI that resolves to a named page.
3. Set an expiry date after the expected decision date, and disable *Download repository*
   if the journal prefers.
4. Cite the resulting `https://anonymous.4open.science/r/<id>/` URL in the blinded
   manuscript instead of the GitHub URL.
5. Check the anonymised view by hand: `LICENSE`, `pyproject.toml` (`authors`, URLs),
   `README.md` (title block, badges, citation), `docs/paper/main.tex` (`\author`,
   `\thanks`), `runs/paper/MANIFEST.md` (commit line).

### Option 2: Blind zip

```bash
# from a clean checkout of the release
git archive --format=tar --prefix=replication/ HEAD | tar -x -C /tmp/blind
cd /tmp/blind/replication
grep -rIl -iE "aakar|mutha" . | grep -v preregistration_2026-12-07   # list files to scrub
# scrub those files (README, LICENSE, pyproject.toml, main.tex \author/\thanks, CITATION.cff)
grep -rIn -iE "aakar|mutha|github.com/aakar" . || echo "clean"
sha256sum -c docs/paper/preregistration_2026-12-07.sha256 --ignore-missing 2>/dev/null \
  || (cd docs/paper && sha256sum -c preregistration_2026-12-07.sha256)   # must still be OK
cd .. && zip -r replication_blind.zip replication -x "*/.git/*"
```

### Blinding the pre-registration link itself

- **OSF:** on the project (and the registration, if offered) create a **view-only link**
  with *Anonymize* checked. It hides contributor names. Cite that link in the blinded
  manuscript and the public DOI in the camera-ready version.
- **OpenTimestamps** proofs are anonymous by construction. Ship the `.ots` file in the blind
  package.
- **Hash.** Cite the SHA-256 in the blinded paper. Referees can check it against any of the
  timestamped copies without learning who registered it.

---

## Checklist (tick before 7 Dec 2026, 09:15 IST)

- [ ] `sha256sum -c` prints `OK` on the exact bytes being uploaded
- [ ] **A.** OSF registration submitted (target Fri 4 Dec) → approved → URL + DOI recorded
- [ ] **B.** `ots stamp` done (by Sat 5 Dec) → `ots upgrade` complete → `.ots` committed and uploaded to OSF
- [ ] **C1.** Repo public → Zenodo toggle on → `v1.0.0` released → DOI in README badge
- [ ] **C2.** arXiv submitted by Thu 3 Dec / Fri 4 Dec 14:00 EST with the pre-registration in `anc/`
- [ ] **C3.** SSRN submitted (reach only; no deadline value)
- [ ] README and the next `main.tex` revision cite the OSF DOI, the `.ots` proof and the Zenodo DOI
- [ ] No Regime A′ data (sessions on or after 2026-12-07) fetched or inspected before the registered read dates (first read no earlier than 2027-03-08; final read no earlier than 2027-06-07)
