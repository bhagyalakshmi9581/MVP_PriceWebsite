[CmdletBinding()]
param(
    [string]$FeedPath = 'feed.json',
    [switch]$Commit
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$terraformDirectory = Join-Path $repositoryRoot 'infra\terraform'
$resolvedFeedPath = if ([System.IO.Path]::IsPathRooted($FeedPath)) {
    $FeedPath
}
else {
    Join-Path $repositoryRoot $FeedPath
}

if (-not (Test-Path -LiteralPath $resolvedFeedPath -PathType Leaf)) {
    throw "Feed file not found: $resolvedFeedPath"
}

$feedContent = [System.IO.File]::ReadAllText($resolvedFeedPath, [System.Text.Encoding]::UTF8)
try {
    $feed = ConvertFrom-Json -InputObject $feedContent -ErrorAction Stop
}
catch {
    throw "Feed file is not valid JSON: $($_.Exception.Message)"
}

if ($feed -isnot [System.Array] -or $feed.Count -eq 0) {
    throw 'Feed file must contain a non-empty JSON array.'
}

$terraform = (Get-Command terraform -ErrorAction Stop).Source
$gcloud = (Get-Command gcloud -ErrorAction Stop).Source

function Get-CommandOutput {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Executable,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,
        [Parameter(Mandatory = $true)]
        [string]$Description
    )

    $output = & $Executable @Arguments
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$Description failed with exit code $exitCode."
    }

    $value = ($output -join [Environment]::NewLine).Trim()
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw "$Description returned an empty value."
    }

    return $value
}

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Executable,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,
        [Parameter(Mandatory = $true)]
        [string]$Description
    )

    & $Executable @Arguments
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$Description failed with exit code $exitCode."
    }
}

function Get-TerraformOutput {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name
    )

    Get-CommandOutput `
        -Executable $terraform `
        -Arguments @("-chdir=$terraformDirectory", 'output', '-raw', $Name) `
        -Description "Reading Terraform output '$Name'"
}

$project = Get-TerraformOutput -Name 'project_id'
$region = Get-TerraformOutput -Name 'region'
$bucket = Get-TerraformOutput -Name 'feed_staging_bucket'
$sqlInstance = Get-TerraformOutput -Name 'cloud_sql_instance_connection_name'
$network = Get-TerraformOutput -Name 'vpc_network_name'
$subnet = Get-TerraformOutput -Name 'vpc_subnet_name'
$importer = Get-TerraformOutput -Name 'feed_importer_workload_service_account'
$feedUri = "gs://$bucket/feed.json"

$image = Get-CommandOutput `
    -Executable $gcloud `
    -Arguments @(
        'run', 'services', 'describe', 'lowestprice-api',
        "--region=$region",
        "--project=$project",
        '--format=value(spec.template.spec.containers[0].image)'
    ) `
    -Description 'Reading the deployed API image'

$importMode = if ($Commit) { '--commit' } else { '--dry-run' }
$jobArguments = "-m,app.import_feed,--source=$feedUri,$importMode"
$feedJob = 'lowestprice-feed-import'

if ($Commit) {
    Write-Host 'Commit mode selected: valid offers will be written to the production catalog.'
}
else {
    Write-Host 'Dry-run mode selected: the feed will be validated without changing products or offers.'
}

Write-Host "Uploading $resolvedFeedPath to $feedUri"
Invoke-CheckedCommand `
    -Executable $gcloud `
    -Arguments @('storage', 'cp', $resolvedFeedPath, $feedUri) `
    -Description 'Uploading the product feed'

Write-Host "Deploying Cloud Run job '$feedJob' with image $image"
Invoke-CheckedCommand `
    -Executable $gcloud `
    -Arguments @(
        'run', 'jobs', 'deploy', $feedJob,
        "--image=$image",
        "--region=$region",
        "--project=$project",
        "--service-account=$importer",
        '--command=python',
        "--args=$jobArguments",
        '--set-secrets=DATABASE_URL=lowestprice-database-url:latest',
        "--set-cloudsql-instances=$sqlInstance",
        "--network=$network",
        "--subnet=$subnet",
        '--vpc-egress=private-ranges-only',
        '--max-retries=0'
    ) `
    -Description 'Deploying the feed import job'

Write-Host "Executing Cloud Run job '$feedJob'"
Invoke-CheckedCommand `
    -Executable $gcloud `
    -Arguments @(
        'run', 'jobs', 'execute', $feedJob,
        "--region=$region",
        "--project=$project",
        '--wait'
    ) `
    -Description 'Executing the feed import job'

if ($Commit) {
    Write-Host 'Feed import completed in commit mode.'
}
else {
    Write-Host 'Dry-run completed. Review the job output, then rerun with -Commit to write valid offers.'
}
