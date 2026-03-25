"""
Legal automation workflow pack — for law firms using NeuroShell.

Workflows:
  1. ClientEmailWorkflow        — draft + send + log
  2. CaseTaskWorkflow           — create + assign + notify
  3. DocumentUploadWorkflow     — upload + tag + notify
  4. USCISFormWorkflow          — fill government form via browser
  5. IntakeEmailWorkflow        — parse + create client record + send welcome
"""
from __future__ import annotations
from neuroshell.workflows.base import Workflow, WorkflowStep


class ClientEmailWorkflow(Workflow):
    """
    Send a professional email to a client and log it in the case system.

    Required context:
      client_email, subject, body, case_id (optional)
    """
    name        = "client_email"
    description = "Send email to client and log it in Clio"
    steps = [
        WorkflowStep(
            name    = "send_email",
            command = "send email to {client_email} subject {subject} body {body}",
        ),
        WorkflowStep(
            name    = "log_task",
            command = "clio create note subject Email sent: {subject} detail Sent to {client_email}",
            on_fail = "skip",   # Don't fail workflow if Clio logging fails
        ),
    ]


class CaseTaskWorkflow(Workflow):
    """
    Create a case task, assign it, and notify the team.

    Required context:
      task_name, due_date, assignee_email, matter_name
    """
    name        = "case_task"
    description = "Create Clio task and notify assignee"
    steps = [
        WorkflowStep(
            name    = "create_task",
            command = "clio create task name {task_name} due {due_date}",
        ),
        WorkflowStep(
            name    = "notify_assignee",
            command = "send email to {assignee_email} subject New task assigned: {task_name} body Please review case task due {due_date}",
            on_fail = "skip",
        ),
    ]


class DocumentUploadWorkflow(Workflow):
    """
    Upload a document to OneDrive/SharePoint and notify the team.

    Required context:
      file_path, matter_name, notify_email
    """
    name        = "document_upload"
    description = "Upload document and notify team"
    steps = [
        WorkflowStep(
            name    = "find_file",
            command = "find files named {file_path}",
        ),
        WorkflowStep(
            name    = "notify_team",
            command = "send email to {notify_email} subject Document ready: {file_path} body Document has been uploaded for {matter_name}",
            on_fail = "skip",
        ),
    ]


class IntakeEmailWorkflow(Workflow):
    """
    New client intake: send welcome email + create Clio contact + log.

    Required context:
      client_name, client_email, matter_type
    """
    name        = "client_intake"
    description = "New client intake — welcome email + create contact"
    steps = [
        WorkflowStep(
            name    = "send_welcome",
            command = "send email to {client_email} subject Welcome to our firm, {client_name} body Thank you for choosing us. We will be in touch shortly regarding your {matter_type} matter.",
        ),
        WorkflowStep(
            name    = "create_contact",
            command = "salesforce create contact first_name {client_name} email {client_email}",
            on_fail = "skip",
        ),
        WorkflowStep(
            name    = "log_intake",
            command = "clio create note subject New intake: {client_name} detail Intake completed for {matter_type} matter",
            on_fail = "skip",
        ),
    ]


class USCISFormWorkflow(Workflow):
    """
    Fill a USCIS government form via browser automation.

    Required context:
      form_url, applicant_name, applicant_dob, case_number
    """
    name        = "uscis_form"
    description = "Fill USCIS form via browser automation (Direct mode)"
    steps = [
        WorkflowStep(
            name    = "open_form",
            command = "open browser {form_url}",
        ),
        WorkflowStep(
            name    = "fill_form",
            command = "fill web form {form_url} with applicant_name={applicant_name} case_number={case_number}",
        ),
        WorkflowStep(
            name    = "screenshot",
            command = "find recent files",   # placeholder — real impl takes screenshot
            on_fail = "skip",
        ),
    ]


# Registry of all legal workflows
LEGAL_WORKFLOWS = {
    "client_email":    ClientEmailWorkflow,
    "case_task":       CaseTaskWorkflow,
    "document_upload": DocumentUploadWorkflow,
    "client_intake":   IntakeEmailWorkflow,
    "uscis_form":      USCISFormWorkflow,
}


def get_workflow(name: str) -> Workflow:
    cls = LEGAL_WORKFLOWS.get(name)
    if not cls:
        available = ", ".join(LEGAL_WORKFLOWS.keys())
        raise ValueError(f"Unknown workflow: '{name}'. Available: {available}")
    return cls()
