use std::io;
use std::path::{Path, PathBuf};
use std::process::Command;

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
    Ok(marker(data, "fleet.sealed")? || marker(data, "fleet-store.key")?)
}

fn marker(data: &Path, name: &str) -> io::Result<bool> {
    match data.join(name).symlink_metadata() {
        Ok(_) => Ok(true),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(error) => Err(error),
    }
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
