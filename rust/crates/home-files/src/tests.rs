use home::layout;
use home::tracker::Issuers;
use std::fs;
use std::path::PathBuf;

const FLOW: &str = include_str!("../../home/src/flow/test-flow.toml");

struct Scratch(PathBuf);

impl Drop for Scratch {
    fn drop(&mut self) {
        let _removed = fs::remove_dir_all(&self.0);
    }
}

fn skill(at: &std::path::Path, text: &str) -> std::io::Result<()> {
    fs::create_dir_all(at)?;
    fs::write(at.join("SKILL.md"), text)
}

#[test]
fn install_replaces_its_own_copies_and_keeps_skills_installed_some_other_way()
-> Result<(), Box<dyn std::error::Error>> {
    let scratch = Scratch(
        std::env::temp_dir()
            .join(format!("home-files-skills-{}", std::process::id())),
    );
    let (home, user) = (scratch.0.join("home"), scratch.0.join("user"));
    let skills = home.join("skills");
    skill(&skills.join("build"), "build")?;
    skill(&skills.join("tdd"), "tdd")?;
    fs::create_dir_all(skills.join("tdd/more"))?;
    fs::write(skills.join("tdd/more/cycle.md"), "red, green")?;
    skill(&skills.join("theirs"), "the home's")?;
    fs::create_dir_all(skills.join("notes"))?;
    let folders = [".claude/skills", ".agents/skills"].map(|at| user.join(at));
    skill(&folders[0].join("theirs"), "installed by hand")?;

    super::install(&home, &user)?;
    for folder in &folders {
        assert_eq!(fs::read_to_string(folder.join("build/SKILL.md"))?, "build");
        assert_eq!(
            fs::read_to_string(folder.join("tdd/more/cycle.md"))?,
            "red, green"
        );
        assert!(!folder.join("notes").exists());
    }
    assert_eq!(
        fs::read_to_string(folders[0].join("theirs/SKILL.md"))?,
        "installed by hand"
    );
    assert_eq!(
        fs::read_to_string(folders[1].join("theirs/SKILL.md"))?,
        "the home's"
    );

    fs::remove_dir_all(skills.join("tdd"))?;
    fs::write(skills.join("build/SKILL.md"), "build again")?;
    let outside = user.join(".claude/outside");
    fs::create_dir_all(&outside)?;
    let listing = folders[0].join(".home-skills");
    let listed = fs::read_to_string(&listing)?;
    fs::write(&listing, format!("{listed}../outside\n"))?;
    let said = super::install(&home, &user)?;
    assert!(outside.is_dir(), "a listed path out of the folder stays");
    for folder in &folders {
        assert!(!folder.join("tdd").exists(), "{said}");
        assert_eq!(
            fs::read_to_string(folder.join("build/SKILL.md"))?,
            "build again"
        );
    }
    assert_eq!(
        fs::read_to_string(folders[0].join("theirs/SKILL.md"))?,
        "installed by hand"
    );
    assert!(said.contains("theirs"), "{said}");
    Ok(())
}

#[test]
fn the_home_s_md_issue_files_are_read_beside_its_projects()
-> std::io::Result<()> {
    let scratch = Scratch(
        std::env::temp_dir().join(format!("home-files-{}", std::process::id())),
    );
    let issues = scratch.0.join("issues/a1b2c3");
    fs::create_dir_all(&issues)?;
    fs::write(issues.join("one.md"), "+++\n+++\n")?;
    fs::write(issues.join("notes.txt"), "not an issue")?;
    fs::write(
        scratch.0.join(layout::HOME_FILE),
        format!("{FLOW}\n[projects.a1b2c3]\n"),
    )?;
    let home = super::read(&scratch.0, Issuers::default()).snapshot;
    let stems: Vec<&str> = home
        .graph()
        .problems
        .iter()
        .map(|problem| problem.record.as_str())
        .collect();
    assert_eq!(stems, ["one"]);
    assert!(
        home.listing_problems()
            .iter()
            .any(|problem| problem
                .starts_with("home.toml [projects.a1b2c3]: ")),
        "{:?}",
        home.listing_problems()
    );
    Ok(())
}

#[test]
fn configuration_reads_do_not_refresh_issue_records() -> std::io::Result<()> {
    let scratch = Scratch(
        std::env::temp_dir()
            .join(format!("home-configuration-{}", std::process::id())),
    );
    let issues = scratch.0.join("issues/a1b2c3");
    fs::create_dir_all(&issues)?;
    fs::write(
        scratch.0.join(layout::HOME_FILE),
        format!(
            "{FLOW}\n[projects.a1b2c3]\nname = \"local\"\ntitle = \"Local\"\nroot = \"fc27e50efb661d7ef4a45d3edbe0234ff0a6fbd5\"\n"
        ),
    )?;
    fs::write(issues.join("invalid.md"), "not an issue")?;
    let configuration = super::configuration(&scratch.0, Issuers::default());
    assert_eq!(configuration.projects().len(), 1);
    assert_eq!(configuration.graph().problems, Vec::new());
    assert_eq!(configuration.graph().issues, Vec::new());
    Ok(())
}
