# Optional helper: run only under the account which will execute the TLS ingress.
# Creates a new directory; never changes ACLs of any existing deployment.
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'ROCTDOWN'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$path = Join-Path $root ('tls-private-' + ([Guid]::NewGuid().ToString('N')))
New-Item -ItemType Directory -Path $path | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$access = New-Object Security.AccessControl.DirectorySecurity
$access.SetOwner($sid)
$access.SetAccessRuleProtection($true, $false)
$inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
$propagate = [Security.AccessControl.PropagationFlags]::None
$allow = [Security.AccessControl.AccessControlType]::Allow
foreach ($identity in @($sid, ([Security.Principal.SecurityIdentifier]::new('S-1-5-18')), ([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')))) {
    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
        $identity, [Security.AccessControl.FileSystemRights]::FullControl, $inherit, $propagate, $allow)
    $access.AddAccessRule($rule)
}
Set-Acl -LiteralPath $path -AclObject $access
Write-Output $path
