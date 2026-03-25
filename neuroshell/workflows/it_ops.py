"""
IT Operations workflow pack.

Workflows:
  1. ServerHealthCheckWorkflow  — check status + alert on issues
  2. DeployWorkflow             — pull + restart + verify
  3. LogCollectionWorkflow      — gather + send report
  4. IncidentWorkflow           — notify + ticket + escalate
"""
from __future__ import annotations
from neuroshell.workflows.base import Workflow, WorkflowStep


class ServerHealthCheckWorkflow(Workflow):
    """
    Check server health and alert if issues found.

    Required context:
      host, alert_email
    """
    name        = "server_health"
    description = "Check server status and alert on issues"
    steps = [
        WorkflowStep(
            name    = "check_status",
            command = "ssh check server status on {host}",
        ),
        WorkflowStep(
            name    = "check_disk",
            command = "ssh run command df -h on {host}",
            on_fail = "skip",
        ),
        WorkflowStep(
            name    = "check_memory",
            command = "ssh run command free -m on {host}",
            on_fail = "skip",
        ),
    ]


class IncidentWorkflow(Workflow):
    """
    Incident response: notify team + create ticket + escalate.

    Required context:
      incident_name, severity, team_email, oncall_email
    """
    name        = "incident_response"
    description = "Incident notification + ticket + escalation"
    steps = [
        WorkflowStep(
            name    = "notify_team",
            command = "send email to {team_email} subject INCIDENT: {incident_name} body Severity: {severity}. Please investigate immediately.",
        ),
        WorkflowStep(
            name    = "create_task",
            command = "clio create task name INCIDENT: {incident_name} due today",
            on_fail = "skip",
        ),
        WorkflowStep(
            name    = "escalate_oncall",
            command = "send email to {oncall_email} subject ESCALATION: {incident_name} body This incident requires immediate attention.",
            on_fail = "skip",
        ),
    ]


IT_WORKFLOWS = {
    "server_health":     ServerHealthCheckWorkflow,
    "incident_response": IncidentWorkflow,
}
