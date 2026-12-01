use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use home::ProjectId;
use home::checkout::Root;

use home::configuration::Configuration;
use home::issue::{self, storage};
use home::layout::{self, IssueLocation};
use home::skills;
use home::tracker::{Ids, Issuers};

mod home_file;
mod store;

pub use home_file::record;
pub use store::FolderStore;

#[must_use]
pub fn configuration(
    root: &Path,
    issuers: Issuers,
) -> home::flow::snapshot::Snapshot {
    layout::inputs(configured(root), Vec::new(), issuers)
        .read()
        .snapshot
}

#[must_use]
pub fn read(root: &Path, issuers: Issuers) -> storage::ReadHome {
    let configuration = configured(root);
    let records = folders(&root.join(layout::ISSUES))
        .iter()
        .filter_map(|folder| ProjectId::parse(folder))
        .flat_map(|project| issues(root, project))
        .collect();
    let mut inputs = layout::inputs(configuration, records, issuers);
    inputs.observed_at = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .ok()
        .map(home::UnixMillis::since_epoch);
    inputs.read()
}

fn configured(root: &Path) -> Configuration {
    Configuration {
        home_file: text(root, layout::HOME_FILE),
        retired: layout::RETIRED
            .iter()
            .filter(|path| root.join(path).exists())
            .map(|path| String::from(*path))
            .collect(),
    }
}

#[must_use]
pub fn root(path: &Path) -> Root {
    let mut entries: Vec<String> = folders(path)
        .into_iter()
        .flat_map(|name| {
            let deeper = if name.starts_with('.') {
                Vec::new()
            } else {
                folders(&path.join(&name))
            };
            let inner: Vec<String> = deeper
                .into_iter()
                .map(|inner| format!("{name}/{inner}"))
                .collect();
            core::iter::once(name).chain(inner)
        })
        .collect();
    entries.sort();
    Root {
        path: path.to_string_lossy().into_owned(),
        entries,
    }
}

#[must_use]
pub fn names(path: &Path) -> Vec<String> {
    entries(path).map(|(name, _)| name).collect()
}

fn issues(
    root: &Path,
    project: ProjectId,
) -> Vec<(IssueLocation, Result<String, String>)> {
    let names = entries(&root.join(layout::issues(&project)))
        .map(|(name, _)| name)
        .collect();
    layout::issue_files(&project, names)
        .into_iter()
        .map(|file| {
            let read = text(root, &file.path);
            (file, read)
        })
        .collect()
}

fn folders(path: &Path) -> Vec<String> {
    let mut found: Vec<String> = entries(path)
        .filter(|(_, folder)| *folder)
        .map(|(name, _)| name)
        .collect();
    found.sort();
    found
}

fn entries(path: &Path) -> impl Iterator<Item = (String, bool)> {
    fs::read_dir(path)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| {
            let folder = entry.path().is_dir();
            Some((entry.file_name().into_string().ok()?, folder))
        })
}

#[must_use]
pub fn user() -> Option<PathBuf> {
    std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .map(PathBuf::from)
}

pub fn install(home: &Path, user: &Path) -> Result<String, String> {
    let source = home.join(skills::SKILLS);
    let offered: Vec<(String, bool)> = folders(&source)
        .into_iter()
        .map(|name| {
            let skill = source.join(&name).join(skills::SKILL_FILE).is_file();
            (name, skill)
        })
        .collect();
    skills::HARNESSES
        .iter()
        .map(|harness| {
            let folder = user.join(harness);
            harnessed(&folder, &source, offered.clone())
                .map_err(|err| format!("{}: {err}", folder.display()))
        })
        .collect()
}

fn harnessed(
    folder: &Path,
    source: &Path,
    offered: Vec<(String, bool)>,
) -> io::Result<String> {
    fs::create_dir_all(folder)?;
    let listing = fs::read_to_string(folder.join(skills::LISTING)).ok();
    let plan = skills::plan(
        &folder.display().to_string(),
        listing.as_deref(),
        &names(folder),
        offered,
    );
    plan.remove
        .iter()
        .map(|name| folder.join(name))
        .filter(|path| path.exists())
        .try_for_each(fs::remove_dir_all)?;
    fs::write(folder.join(skills::LISTING), &plan.listing)?;
    plan.copy
        .iter()
        .try_for_each(|name| copy(&source.join(name), &folder.join(name)))?;
    Ok(plan.said)
}

fn copy(from: &Path, to: &Path) -> io::Result<()> {
    fs::create_dir_all(to)?;
    fs::read_dir(from)?.try_for_each(|read| {
        let entry = read?;
        let target = to.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            copy(&entry.path(), &target)
        } else {
            fs::copy(entry.path(), target).map(drop)
        }
    })
}

fn text(root: &Path, path: &str) -> Result<String, String> {
    fs::read_to_string(root.join(path)).map_err(|err| err.to_string())
}

#[must_use]
pub fn issue(
    flow: &home::flow::Flow,
    ids: &Ids,
    target: &issue::Read,
    text: Option<&str>,
) -> Option<storage::Loaded> {
    text.map(|contents| storage::load(flow, ids, target, contents))
}

#[cfg(test)]
mod tests;
