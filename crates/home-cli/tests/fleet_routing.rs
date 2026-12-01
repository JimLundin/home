#![cfg(unix)]

use std::fs;
use std::io;
use std::os::unix::fs::PermissionsExt as _;
use std::path::PathBuf;
use std::process::Command;

struct Scratch(PathBuf);

impl Drop for Scratch {
    fn drop(&mut self) {
        let _removed = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn routes_the_selected_fleet_directory_to_conductor() -> io::Result<()> {
    let scratch = Scratch(
        std::env::temp_dir()
            .join(format!("home-fleet-routing-{}", std::process::id())),
    );
    let fleet = scratch.0.join("fleet data");
    let default = scratch.0.join("share");
    fs::create_dir_all(&fleet)?;
    fs::create_dir_all(&default)?;
    fs::write(fleet.join("fleet.sealed"), [])?;
    fs::write(scratch.0.join("home.toml"), "")?;

    let cli = |path: &str| {
        let mut command = Command::new(env!("CARGO_BIN_EXE_home"));
        command
            .current_dir(&scratch.0)
            .env("XDG_DATA_HOME", &default)
            .env("PATH", path);
        command
    };
    let fleet_data = fleet.to_string_lossy();
    let args = [
        "issue",
        "list",
        "sample",
        "--offline",
        "--data-dir",
        &fleet_data,
    ];
    let missing = cli("").args(args).output()?;
    assert_eq!(missing.status.code(), Some(1));
    assert!(
        String::from_utf8_lossy(&missing.stdout).contains(
            "fleet commands require Conductor's orchestrator on PATH"
        )
    );

    let bridge = scratch.0.join("orchestrator");
    fs::write(&bridge, "#!/bin/sh\nprintf '<%s>\\n' \"$@\"\nexit 17\n")?;
    fs::set_permissions(&bridge, fs::Permissions::from_mode(0o755))?;
    let bin_path = scratch.0.to_string_lossy();
    let routed = cli(&bin_path).args(args).output()?;
    assert_eq!(routed.status.code(), Some(17));
    assert_eq!(
        String::from_utf8_lossy(&routed.stdout),
        format!(
            "<home>\n<-->\n<issue>\n<list>\n<sample>\n<--offline>\n<--data-dir>\n<{fleet_data}>\n"
        ),
    );

    let local = cli(&bin_path)
        .args(["issue", "list", "sample", "--offline"])
        .output()?;
    assert_eq!(local.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&local.stdout).contains("unknown project"));
    Ok(())
}
