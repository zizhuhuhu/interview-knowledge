$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    & '.\.venv\Scripts\python.exe' -m app.cli init
    if ($LASTEXITCODE -ne 0) { throw 'Admin initialization failed' }
    $credentialPath = Join-Path $PSScriptRoot '.secrets\admin-initial.txt'
    if (Test-Path -LiteralPath $credentialPath) {
        $credentialAcl = [System.Security.AccessControl.FileSecurity]::new()
        $credentialAcl.SetAccessRuleProtection($true, $false)
        $ownerSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
        $systemSid = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18')
        $credentialAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($ownerSid, 'FullControl', 'Allow'))
        $credentialAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($systemSid, 'FullControl', 'Allow'))
        # Apply only the DACL; Set-Acl may also request audit privileges on an existing protected file.
        [System.IO.FileSystemAclExtensions]::SetAccessControl(
            [System.IO.FileInfo]::new($credentialPath), $credentialAcl
        )
    }
} finally { Pop-Location }
