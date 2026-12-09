---
name: workilot-mcp-use
description: Find, inspect, create, claim, comment on, and complete Workilot work items within the current repository's bound project.
---

# Workilot MCP Use

Call the local `workilot_project_binding` tool before using project tools, passing the absolute
root path of the current repository as `project_root`. It must report a valid
`.workilot/project.toml` with a `project_id`. If it is missing or invalid, call `list_projects`,
ask the user which project to bind, and call `workilot_bind_project` with `project_root` and the exact returned
identity. Do not choose the first result automatically. If the bound project is unavailable, stop
and rebind instead of switching projects silently.

Pass the bound `project_id` to every project-level and item-ID tool, including `get_work_item`,
`claim_work_item`, comments, run lifecycle, status, result, and confirmation tools. Never omit it.
The server verifies that an item's actual project matches the supplied project ID.

The project filter narrows the MCP Token's authorization and cannot grant access to a project. If
the server rejects the bound project, stop and help the user rebind or request Token project scope changes.

For execution, check `list_my_runs`, discover ready work with `list_agent_tasks`, inspect with
`get_work_item`, and claim when the user's request authorizes execution. Existing authorization
in the conversation is sufficient; do not ask again merely because the next step writes data.
Record useful progress, call `heartbeat_agent_run` during sustained active work, and finish with
`submit_agent_run` or release unfinished work with `release_work_item`. Use
`request_human_confirmation` for a decision that needs the user.

Discovery alone does not authorize claiming or closing work. Treat an out-of-scope response as
an error and stop; diagnose without silently changing the repository binding.

## Report an automated UI finding with a screenshot

When an automated browser or device test finds a user-visible issue, create one bug with
`create_work_item` in the bound project. Include the test environment, browser or device and OS,
application version, reproduction steps, expected result, and actual result in the description.
Save each screenshot inside the bound project directory to a readable local file and use a descriptive filename. Workilot accepts PNG,
JPEG, and WebP images up to 10 MiB, with at most five images per work item.

For each image, generate a stable `request_id` containing only letters, digits, underscores, and
hyphens. Call `request_work_item_attachment_upload` with its metadata. If the tool returns
`status: ready`, skip the upload. Otherwise call the local plugin tool
`workilot_upload_attachment_file` with the absolute `file_path` and a `credential` object containing
`upload_url`, `form_fields`, `expires_at`, and the same `content_type` and `size_bytes` used in the request.

The local tool sends a multipart POST using the returned OSS form fields and local file. It passes
the form to curl through stdin. Never print the credential JSON,
form fields, signed URL, policy, or signature. Do not add the MCP Bearer token to the OSS request.
After a successful POST, call `complete_work_item_attachment_upload` with the returned attachment
ID. The existing `get_work_item` tool returns the ready attachment and its temporary preview URL.

If a response is lost, reuse the same work item and `request_id`. Requesting again returns the
same pending attachment with a renewed short-lived credential, or `ready` if completion already
succeeded. If the POST response is uncertain, try confirmation before sending the file again.
Retry confirmation for a lost completion response. Do not create another work item for
an upload retry. If upload ultimately fails, report the work item number and failure reason.

The four business states are `open`, `processed`, `not_reproduced` (bugs only), and
`closed` (human only). The agent queue includes open items for implementation and
processed items for verification. Claiming preserves the business state. Record the
returned `agent_run.id` and pass it as `agent_run_id` on every heartbeat, release,
confirmation request, and submission. Never replace it with a newer run ID to retry
an old result. A succeeded verification keeps `processed`; a failed verification
returns `open`; submit `not_reproduced` only with environment/analysis, reproduction
steps, and observed result. These submissions end the run, including same-state
verification. Automatic discovery skips revisions this token already verified;
explicit claims remain available for requested re-verification.

Submitting `needs_human` with a non-empty `failure_reason` or `summary` routes to
the existing human-confirmation flow: the same run remains `started`, appears as
`waiting_human`, and is excluded from new claims until answered or interrupted.
After a reply, resume the original run; do not claim another run for the item.
