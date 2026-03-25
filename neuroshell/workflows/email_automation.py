"""
Email automation workflows — for any business using NeuroShell.

Workflows:
  1. BulkEmailWorkflow      — send to list with personalization
  2. FollowUpWorkflow       — send follow-up after N days
  3. AlertEmailWorkflow     — trigger email on condition
"""
from __future__ import annotations
from neuroshell.workflows.base import Workflow, WorkflowStep


class BulkEmailWorkflow(Workflow):
    """
    Send personalized email to a list of recipients.

    Required context:
      recipients (list), subject_template, body_template
    """
    name        = "bulk_email"
    description = "Send personalized emails to a list"

    def run_for_recipients(self, recipients, subject: str, body: str,
                            dry_run: bool = False):
        results = []
        for r in recipients:
            ctx = {"client_email": r, "subject": subject, "body": body}
            self.steps = [WorkflowStep(
                name    = "send",
                command = "send email to {client_email} subject {subject} body {body}",
            )]
            results.append(self.run(ctx, dry_run=dry_run))
        return results


class FollowUpWorkflow(Workflow):
    """
    Schedule a follow-up email.

    Required context:
      client_email, days, topic
    """
    name        = "follow_up"
    description = "Schedule follow-up email"
    steps = [
        WorkflowStep(
            name    = "schedule_followup",
            command = "remind me in {days} days to follow up with {client_email} about {topic}",
        ),
    ]


class AlertEmailWorkflow(Workflow):
    """
    Send an alert email with context.

    Required context:
      alert_to, alert_subject, alert_body
    """
    name        = "alert_email"
    description = "Send alert email"
    steps = [
        WorkflowStep(
            name    = "send_alert",
            command = "send email to {alert_to} subject ALERT: {alert_subject} body {alert_body}",
        ),
    ]


EMAIL_WORKFLOWS = {
    "bulk_email":    BulkEmailWorkflow,
    "follow_up":     FollowUpWorkflow,
    "alert_email":   AlertEmailWorkflow,
}
