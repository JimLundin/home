use std::io;
use std::path::{Path, PathBuf};
use std::process::Command;

use home::backend::{
    access_requested, board_requested, issue_query, requested,
};
use home::milestone;

/// The selected data directory for commands parsed before the issue flow.
pub fn data(args: &[String]) -> Option<Option<&str>> {
    if let Some(query) = issue_query(args) {
        return query.ok().map(|query| query.data);
    }
    if let Some((_, data)) =
        access_requested(args).or_else(|| board_requested(args))
    {
        return Some(data);
    }
    if requested(args).is_some()
        || milestone::asked(args).is_some_and(|query| query.is_ok())
    {
        return Some(None);
    }
    None
}

pub fn dispatch(args: &[String], data: Option<&str>) -> Option<(String, u8)> {
    let path =
        project_runtime::data_dir_or_default(data.map(PathBuf::from)).ok()?;
    match joined(&path) {
        Ok(false) => None,
        Ok(true) => Some(delegate(args)),
        Err(error) => {
            Some((format!("home: checking fleet membership: {error}\n"), 1))
        }
    }
}

pub fn joined(data: &Path) -> io::Result<bool> {
    for name in ["fleet.sealed", "fleet-store.key"] {
        match data.join(name).symlink_metadata() {
            Ok(_) => return Ok(true),
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
    }
    Ok(false)
}

fn delegate(args: &[String]) -> (String, u8) {
    match Command::new("orchestrator")
        .args(["home", "--"])
        .args(args)
        .status()
    {
        Ok(status) => (
            String::new(),
            status
                .code()
                .and_then(|code| u8::try_from(code).ok())
                .unwrap_or(1),
        ),
        Err(error) => (
            format!(
                "home: fleet commands require Conductor's orchestrator on PATH: {error}\n"
            ),
            1,
        ),
    }
}
