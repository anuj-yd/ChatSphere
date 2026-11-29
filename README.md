# ChatSphere — Connect Naturally

ChatSphere is an academic Django messaging application for INT253: Web Development in Python Using Django. It demonstrates secure authentication, profiles, private and group conversations, Fetch API polling, cookies, sessions, ORM relationships, admin configuration, forms, and automated tests.

## Quick start

1. Install Python 3.12+ and create a virtual environment: `py -m venv .venv`
2. Activate it: `.\.venv\Scripts\Activate.ps1`
3. Install packages: `pip install -r requirements.txt`
4. Configure the required environment variables for your environment. See `.env.example` and `DEPLOYMENT.md`; `.env` is not loaded automatically.
5. Run `py manage.py migrate`, then `py manage.py runserver`.

For production setup, persistent storage, HTTPS, static files, SMTP, and the scheduled-message worker, see [DEPLOYMENT.md](DEPLOYMENT.md).

The landing page links to the ChatSphere GitHub repository. Optionally set `CONTACT_NAME`, `CONTACT_EMAIL`, and `CONTACT_GITHUB_URL` as environment variables to customize the designer credit and contact links. The email link is hidden until an address is configured.

Create an admin with `py manage.py createsuperuser`. Generate development data with `py manage.py seed_demo`; demo users use `DemoPass123!` and must never be deployed to production.

## Core features

- Built-in Django registration, login, POST logout, remembered sessions, and password changes.
- One-to-one profile with image validation, display name, bio, initials avatar, and last-seen field.
- Concurrency-safe private conversations, member-scoped group chat, read markers, ownership checks, edit/delete APIs, and message polling.
- Responsive three-column messaging UI, light/dark preference cookie, CSRF-protected Fetch requests, and Django Admin moderation.

## Email verification and OTP login

Registration requires a six-digit email code. Registered users can also choose email OTP on the sign-in page. Codes are valid for two minutes, are bound to the browser session, and can be used once. A code is locked after five incorrect attempts, and requests for the same email and purpose are limited to one per minute. Existing accounts with duplicate email addresses cannot use OTP login until an administrator resolves the duplicates.

Configure an SMTP provider using environment variables before starting the server. For example, in PowerShell:

```powershell
$env:EMAIL_HOST = 'smtp.example.com'
$env:EMAIL_PORT = '587'
$env:EMAIL_HOST_USER = 'your-smtp-user'
$env:EMAIL_HOST_PASSWORD = 'your-smtp-password'
$env:DEFAULT_FROM_EMAIL = 'ChatSphere <your-verified-sender@example.com>'
$env:EMAIL_USE_TLS = 'true'
python manage.py migrate
python manage.py runserver
```

Use credentials and a sender address supplied by your email provider. For SSL on port 465, set `EMAIL_USE_SSL=true` and `EMAIL_USE_TLS=false`. Settings are read from the process environment; this project does not automatically load `.env`. For local development only, set `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` to print codes in the server console instead of sending email. Never use the console backend in production. Deploy behind HTTPS and configure an additional shared rate limiter for public-facing deployments.

## Model map

```mermaid
erDiagram
  USER ||--|| PROFILE : owns
  USER ||--o{ CONVERSATION_MEMBER : joins
  CONVERSATION ||--o{ CONVERSATION_MEMBER : has
  CONVERSATION ||--o{ MESSAGE : contains
  USER ||--o{ MESSAGE : sends
```

## URLs

`/accounts/register/`, `/accounts/login/`, `/accounts/profile/`, `/chat/`, `/chat/discover/`, `/chat/conversation/<id>/`, `/chat/group/create/`, and JSON endpoints below `/chat/api/` are named in each app's `urls.py`.

## Testing and verification

Run `py manage.py check`, `py manage.py makemigrations --check --dry-run`, and `py manage.py test`. Tests cover registration, profile creation, login sessions, route protection, private-message uniqueness, message validation, authorization, groups, and theme cookies.

## INT253 syllabus coverage

| Unit | Implementation |
|---|---|
| I | `manage.py`, `config/`, modular apps |
| II | App URLs, `re_path`, views, custom error handlers |
| III | `templates/`, inheritance, includes, conditions and tests |
| IV | Django forms, CSRF, validation, POST/redirect/get |
| V | `chat/models.py`, migrations, ORM, admin, users/groups |
| VI | Built-in sessions/auth, theme cookie, remembered login |

## ORM examples

```python
from chat.models import Message
message = Message.objects.create(conversation=conversation, sender=user, content="Hello")
Message.objects.filter(conversation=conversation)
message.content = "Updated"; message.save()
message.delete()
```

## Security and limits

Chat attachments support JPEG, PNG, WebP, MP3, WAV, OGG, M4A, and WebM files up to 10 MB. They are stored in `private_uploads/` outside the public media directory and served only to conversation members. Include this directory in backups, and do not configure a web server to serve it directly. Audio formats are checked by their file signatures; browser playback depends on codec support.

To send a voice message, use the microphone button, grant microphone access, stop the recording, and preview it before sending. Recordings are limited to 60 seconds and require a browser with MediaRecorder support on HTTPS or localhost.

Secrets are environment-driven, state changes are POST/CSRF protected, ORM prevents SQL injection, templates and client `textContent` prevent message XSS, and every chat endpoint checks membership. The app uses polling rather than WebSockets. Group owners can appoint or remove admins; owners and admins can add and remove ordinary members. The owner cannot leave the group, and ownership transfer is not currently supported.

Group details include an admin-editable name and description, member tags, member and message search, personal favorites, admin-only posting, and a similar-group shortcut. Clear chat hides current messages only for the requesting member. Text exports include visible messages and attachment notices, but not the files themselves. Copied group links work only for existing members and do not grant access. Expiring messages, custom chat lists, and end-to-end encrypted messaging are not implemented.

Chat ticks use recent activity and each member's read marker: one tick means sent, two gray ticks mean the recipient is recently active, and blue ticks mean the recipient opened the conversation at the latest messages. In groups, the indicators aggregate all other current members: two gray ticks mean everyone is recently active, while blue means everyone has read the message. Recent activity is an estimate and gray ticks do not confirm delivery to a device. A read marker stays blue after a recipient goes offline.

## Scheduled messages

In a chat, type a text message and select the calendar-clock button to choose a future date and time in your device's time zone. Use the calendar-clock icon in the navigation rail to see or cancel pending messages and review delivery failures. Scheduling supports text messages; attachments and replies are not currently supported. At delivery, the sender must still be active and allowed to send in that conversation.

Scheduled delivery requires a separate worker process that stays running even when browsers are closed. After applying migrations, start it alongside the Django server:

```powershell
python manage.py migrate
python manage.py run_scheduled_messages
```

The worker checks every 10 seconds, so delivery can be up to roughly 10 seconds after the selected time. Configure a process supervisor to start and restart it for a deployed app. If the worker or database is offline, overdue messages are sent when the worker resumes. `python manage.py run_scheduled_messages --once` processes currently due messages and exits.

## Voice and video calls

One-to-one chats have voice and video call buttons. Both people must be signed in and allow browser microphone access (and camera access for video). Incoming calls appear while the recipient has ChatSphere open. Calls use WebRTC for media and Django polling for signaling; group calls are not supported. The app does not record calls. Microphone and camera access require HTTPS or localhost.

By default no ICE server is configured, so connections may only work on networks that allow direct connections. For calls across restrictive networks, configure a STUN server and usually a TURN relay. Set `WEBRTC_ICE_SERVERS` to a JSON array before starting Django, for example in PowerShell:

```powershell
$env:WEBRTC_ICE_SERVERS = '[{"urls":"stun:your-stun-server.example:3478"}]'
.\.venv\Scripts\python.exe manage.py runserver
```

Replace the example with servers you control or are authorized to use; TURN entries also need credentials. ICE configuration is sent to call participants' browsers, so do not use long-lived privileged credentials. Signaling data is stored temporarily in SQLite and cleared after calls end or expire. Real-world reliability depends on HTTPS, network conditions, browser support, and TURN availability.
