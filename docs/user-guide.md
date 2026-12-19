# Using the secretary

A short guide to the screens, for the sign-offs and the parallel run.

## Getting letters in

- **Upload:** drop files on the Inbox screen (PDF, images, .eml, text; up to
  20 MB each). "File under" puts them straight into a thread you pick.
- **Nextcloud:** put a file in the `Inbox` folder of the Secretary folder, from
  the phone app or a scanner. It is imported within a minute and moved into
  `Originals/`. Files that could not be imported go to `Inbox/Not imported`
  with a note that says why.
- **Gmail:** give a message a `secretary/...` label, for example by a filter on
  `you+taxes@…`. The label after the slash tells Claude which module it is
  probably for. The worker checks every five minutes.

The same file twice is stored once.

## Checking what Claude read

Every new item gets a cover sheet: what it is, who sent it, the summary, the
deadlines, amounts and references, and where to file it. Claude shows how
sure it is. Correct anything that is off, then **Accept and file**, or
**Reject**. Nothing is filed until you accept.

Each accepted letter counts towards the reading score on the Today screen: it
is "read right" when you did not have to change the thread, module, company,
type, date, sender, deadlines or references. Rewording a title does not count.
This is the M2 gate (18 of 20) and the measure for the parallel run.

## Threads

One thread per matter. It shows the letters, the deadlines, who it is with,
known facts and the drafts. Start a thread from a template to get its steps as
a checklist (for example, an objection to an assessment).

"Download as .zip" gives the thread's originals with an overview (deadlines,
references, steps, approved replies), to hand to an accountant yourself.

Filed a letter in the wrong thread? "Move to another thread" under the
letter files it elsewhere; the deadlines it set move with it.

The References card lists the case and assessment numbers of the thread's
letters, as you accepted them. Copy one into a reply with its Copy button.

## Search

The box at the top of the side bar finds letters and threads by title,
sender, summary or reference number. A letter opens in its thread; one that
is not filed yet is in the Inbox.

## Asking Claude

Each thread has **Ask Claude**: ask when something is due, what a letter
said, which reference to quote, or what else is open. Claude looks it up in
the app and answers in a few sentences. It can only look things up; it cannot
file, change or send anything.

## Drafts

In a thread, **Ask Claude for a draft** and say what it should say. Claude
writes it from the thread's letters and lists what you should check, such as
placeholders in square brackets. Then:

- edit it, and **Save changes**,
- **Ask for changes**: Claude rewrites it and keeps your own edits,
- **Approve**, then **Export for mail (.eml)** or **Export as text**. Open the
  file in your mail app or editor and send it yourself.

The app never sends anything. Changing an approved draft withdraws the approval.

## Calendar

Month view and a six-month agenda. Add a deadline by hand, or tick one done.
**Subscribe in your calendar** makes a private link for your calendar app
(open deadlines, with a reminder three days ahead). It works over the VPN only;
a new link stops the old one.

## Recurring deadlines

On the Modules screen, switch on the returns that apply per company: payroll
(monthly), VAT (quarterly), corporate tax (yearly), and income tax for persons.
Their deadlines appear on the calendar months ahead. Switching one off keeps
the deadlines already made; cancel those on the calendar if needed. The due
dates are the standard ones without an extension, so check them once.

## Today

Overdue and coming deadlines, letters to check, drafts to approve or export,
the reading score and what Claude cost this month against the budget. When the
budget is used up, reading and drafting pause until the 1st.

## Account

Click your name in the side bar. You see your passkeys (rename them, remove a
lost one) and can log out every browser at once. The app cannot add a
passkey: make a one-time link on the server with
`python -m app.cli enrol-link --email you@example.nl` and open it on the new
device. A login code (TOTP) works once; the next login needs the next code.
