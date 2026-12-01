use std::fs;
use std::path::Path;

use git2::build::RepoBuilder;
use git2::{
    Config, Cred, CredentialType, FetchOptions, Oid, RemoteCallbacks,
    Repository, StatusOptions,
};
use vcs::discovery::Probe;
use vcs::status::{Checkout, Distance, Upstream};

const HEAD: &str = "HEAD";
const HEADS: &str = "refs/heads/";
const REMOTES: &str = "refs/remotes/";
const ORIGIN: &str = "origin";
const ORIGIN_HEAD: &str = "refs/remotes/origin/HEAD";
const ORIGIN_BRANCHES: &str = "refs/remotes/origin/";
const SSH_USER: &str = "git";

#[must_use]
pub fn probes(paths: &[String]) -> Vec<Probe> {
    paths
        .iter()
        .filter_map(|path| probe(Path::new(path)))
        .collect()
}

fn probe(path: &Path) -> Option<Probe> {
    let at = fs::canonicalize(path).ok()?;
    let repo = Repository::open(&at).ok()?;
    let top = repo.workdir().and_then(|top| fs::canonicalize(top).ok())?;
    let root = root_commit(&repo)?;
    let remote = repo.find_remote(ORIGIN).ok().and_then(|origin| {
        origin
            .url()
            .ok()
            .map(str::trim)
            .filter(|url| !url.is_empty())
            .map(str::to_owned)
    });
    vcs::discovery::observed(
        at.to_str()?.to_owned(),
        top.to_str(),
        vec![root],
        remote,
    )
}

fn root_commit(repo: &Repository) -> Option<String> {
    let head = repo.head().ok()?.peel_to_commit().ok()?;
    core::iter::successors(Some(head), |commit| commit.parent(0).ok())
        .last()
        .map(|first| first.id().to_string())
}

#[must_use]
pub fn status(at: &Path) -> Option<Checkout> {
    let repo = Repository::discover(at).ok()?;
    repo.workdir()?;
    let reference = repo
        .find_reference(HEAD)
        .ok()?
        .symbolic_target()
        .ok()?
        .map(str::to_owned);
    let commit = repo
        .head()
        .ok()
        .and_then(|head| head.peel_to_commit().ok())
        .map(|tip| tip.id());
    let mut options = StatusOptions::new();
    options
        .include_untracked(true)
        .include_ignored(false)
        .renames_head_to_index(true);
    let changed = repo.statuses(Some(&mut options)).ok()?.len();
    Some(Checkout {
        commit: commit.map(|id| id.to_string()),
        branch: reference
            .as_deref()
            .and_then(|name| name.strip_prefix(HEADS))
            .map(str::to_owned),
        upstream: reference
            .as_deref()
            .and_then(|name| upstream(&repo, name, commit)),
        changed,
    })
}

fn upstream(
    repo: &Repository,
    reference: &str,
    commit: Option<Oid>,
) -> Option<Upstream> {
    let tracked = repo.branch_upstream_name(reference).ok()?;
    let full = tracked.as_str().ok()?;
    let name = full
        .strip_prefix(REMOTES)
        .or_else(|| full.strip_prefix(HEADS))
        .unwrap_or(full);
    let distance = commit
        .zip(repo.refname_to_id(full).ok())
        .and_then(|(ours, theirs)| repo.graph_ahead_behind(ours, theirs).ok())
        .and_then(|(ahead, behind)| {
            Some(Distance {
                ahead: u32::try_from(ahead).ok()?,
                behind: u32::try_from(behind).ok()?,
            })
        });
    Some(Upstream {
        name: String::from(name),
        distance,
    })
}

#[must_use]
pub fn origin_default(at: &Path) -> Option<String> {
    Repository::discover(at)
        .ok()?
        .find_reference(ORIGIN_HEAD)
        .ok()?
        .symbolic_target()
        .ok()??
        .strip_prefix(ORIGIN_BRANCHES)
        .filter(|branch| !branch.is_empty())
        .map(String::from)
}

pub fn clone(remote: &str, into: &Path) -> Result<(), vcs::Error> {
    let config = Config::open_default().ok();
    let mut tried = CredentialType::empty();
    let mut callbacks = RemoteCallbacks::new();
    callbacks.credentials(|url, user, allowed| {
        let kind = offered(allowed, tried);
        tried |= kind;
        ambient(config.as_ref(), url, user, kind)
    });
    let mut fetch = FetchOptions::new();
    fetch.remote_callbacks(callbacks);
    RepoBuilder::new()
        .fetch_options(fetch)
        .clone(remote, into)
        .map(drop)
        .map_err(|error| vcs::Error::failed("clone", error.message()))
}

fn offered(allowed: CredentialType, tried: CredentialType) -> CredentialType {
    [
        CredentialType::USERNAME,
        CredentialType::SSH_KEY,
        CredentialType::USER_PASS_PLAINTEXT,
        CredentialType::DEFAULT,
    ]
    .into_iter()
    .find(|kind| allowed.contains(*kind) && !tried.contains(*kind))
    .unwrap_or_else(CredentialType::empty)
}

fn ambient(
    config: Option<&Config>,
    url: &str,
    user: Option<&str>,
    kind: CredentialType,
) -> Result<Cred, git2::Error> {
    let refused = || git2::Error::from_str("no credential opens this remote");
    if kind == CredentialType::USERNAME {
        Cred::username(user.unwrap_or(SSH_USER))
    } else if kind == CredentialType::SSH_KEY {
        Cred::ssh_key_from_agent(user.unwrap_or(SSH_USER))
    } else if kind == CredentialType::USER_PASS_PLAINTEXT {
        Cred::credential_helper(config.ok_or_else(refused)?, url, user)
    } else if kind == CredentialType::DEFAULT {
        Cred::default()
    } else {
        Err(refused())
    }
}

#[cfg(test)]
mod tests;
