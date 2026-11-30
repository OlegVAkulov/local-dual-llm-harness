const { spawnSync } = require("node:child_process");
const { realpathSync } = require("node:fs");
const { isAbsolute, parse, resolve } = require("node:path");

// The workspace owner can change the DACL. Harness also needs WRITE_OWNER
// to put its low-integrity label on this exact directory.
const grantOwnerAccess = String.raw`
$ErrorActionPreference = 'Stop'
$path = $env:DSH_WORKSPACE_ACL_ROOT
$item = Get-Item -LiteralPath $path -Force
if (!$item.PSIsContainer -or $item.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) { exit 1 }
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$sections = [Security.AccessControl.AccessControlSections]'Access,Owner'
$acl = $item.GetAccessControl($sections)
if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 1 }
$right = [Security.AccessControl.FileSystemRights]::TakeOwnership
$rules = $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
foreach ($rule in $rules) {
    if (!$rule.PropagationFlags.HasFlag([Security.AccessControl.PropagationFlags]::InheritOnly) -and
        ($rule.FileSystemRights -band $right)) {
        if ($rule.AccessControlType -eq 'Deny' -or $rule.IdentityReference.Value -eq $sid.Value) { exit 1 }
    }
}
$ownerRule = [Security.AccessControl.FileSystemAccessRule]::new($sid,$right,'Allow')
$acl.AddAccessRule($ownerRule)
$item.SetAccessControl($acl)
exit 0
`;

function prepareOwnedWorkspace(root) {
    if (!process.env.SystemRoot || !isAbsolute(root)) return false;
    const workspace = resolve(root);
    if (workspace === parse(workspace).root) return false;
    try {
        if (realpathSync.native(workspace).toLowerCase() !== workspace.toLowerCase()) return false;
    } catch {
        return false;
    }
    const powershell = resolve(process.env.SystemRoot, "System32/WindowsPowerShell/v1.0/powershell.exe");
    const result = spawnSync(powershell, [
        "-NoProfile", "-NonInteractive", "-EncodedCommand", Buffer.from(grantOwnerAccess, "utf16le").toString("base64"),
    ], {
        env: { ...process.env, DSH_WORKSPACE_ACL_ROOT: workspace },
        stdio: "ignore",
        timeout: 8000,
        windowsHide: true,
    });
    return result.status === 0;
}

exports.name = "harness-workspace-acl";
exports.inject = ["sandbox"];

exports.apply = function apply(ctx) {
    if (process.platform !== "win32") return;
    const provider = ctx.sandbox;
    const original = provider.confine;
    async function confine(argv, policy, signal) {
        try {
            return await original.call(this, argv, policy, signal);
        } catch (error) {
            if (policy.mode !== "workspace-write" || typeof policy.workspaceRoot !== "string"
                || error.code !== "SANDBOX_PREPARATION_FAILED"
                || !error.message.startsWith("sandbox-local: windows-acl workspace grant failed:")
                || !error.message.includes("SetNamedSecurityInfoW failed (Win32 5): grantWrite(")) {
                throw error;
            }
            signal?.throwIfAborted();
            if (!prepareOwnedWorkspace(policy.workspaceRoot)) throw error;
            return original.call(this, argv, policy, signal);
        }
    }
    ctx.effect(() => {
        provider.confine = confine;
        return () => {
            if (provider.confine === confine) provider.confine = original;
        };
    });
};
