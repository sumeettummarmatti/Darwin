"""Email and directory adapter. The directory is also where people's sign-in secrets live."""

from typing import Any

from core.connectors_sdk import Connector


class Directory(Connector):
    def execute(self, action: str, args: dict[str, Any], idem_key: str) -> dict[str, Any]:
        if action == "create_account":
            return self.call("create_account", {**args, "reference": idem_key})
        if action == "suspend_account":
            ref = args.get("employee_ref") or (args.get("data") or {}).get("email")
            return self.call("suspend_account", {"employee_ref": ref, "effective_at": args.get("effective_at"), "reference": idem_key})
        if action == "issue_activation":
            # The directory emails the one-time code itself; it never comes back to us.
            return self.call("issue_activation", {"employee_ref": args["employee_ref"], "expires_at": args["expires_at"],
                                                  "reference": idem_key})
        if action == "activate":
            return self.call("activate", {k: args[k] for k in ("employee_ref", "code", "password", "now")})
        raise ValueError(f"unknown action {action}")

    def query(self, name: str, args: dict[str, Any]) -> Any:
        if name == "accounts":
            return self.call("accounts", {})["accounts"]
        if name == "verify_credential":
            return self.call("verify_credential", {"employee_ref": args["employee_ref"], "password": args["password"]})["ok"]
        return super().query(name, args)


CONNECTOR = Directory
