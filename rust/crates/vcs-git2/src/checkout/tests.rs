use std::fs;
use std::path::Path;

use git2::{BranchType, IndexAddOption, Oid, Repository, Signature};
use vcs::status::{Checkout, Distance, Upstream};

fn commit(
    repo: &Repository,
    reference: &str,
    message: &str,
    parents: &[Oid],
) -> anyhow::Result<Oid> {
    let mut index = repo.index()?;
    index.add_all(["*"], IndexAddOption::DEFAULT, None)?;
    index.write()?;
    let tree = repo.find_tree(index.write_tree()?)?;
    let signature = Signature::now("Home", "home@example.test")?;
    let found = parents
        .iter()
        .map(|parent| repo.find_commit(*parent))
        .collect::<Result<Vec<_>, _>>()?;
    let borrowed: Vec<&git2::Commit<'_>> = found.iter().collect();
    Ok(repo.commit(
        Some(reference),
        &signature,
        &signature,
        message,
        &tree,
        &borrowed,
    )?)
}

fn repository(at: &Path) -> anyhow::Result<(Repository, Oid)> {
    fs::create_dir_all(at.join("inner"))?;
    fs::write(at.join("README.md"), "")?;
    fs::write(at.join("inner/kept"), "")?;
    let mut options = git2::RepositoryInitOptions::new();
    options.initial_head("main");
    let repo = Repository::init_opts(at, &options)?;
    let first = commit(&repo, "HEAD", "first", &[])?;
    Ok((repo, first))
}

fn tracking(at: &Path) -> anyhow::Result<(Repository, Oid)> {
    let (repo, first) = repository(at)?;
    repo.remote("origin", "https://example.test/owner/work.git")?;
    repo.reference("refs/remotes/origin/main", first, true, "fetched")?;
    repo.reference_symbolic(
        "refs/remotes/origin/HEAD",
        "refs/remotes/origin/main",
        true,
        "fetched",
    )?;
    repo.find_branch("main", BranchType::Local)?
        .set_upstream(Some("origin/main"))?;
    Ok((repo, first))
}

#[test]
fn a_repository_s_root_is_the_first_commit_of_its_first_parent_history()
-> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let (repo, first) = repository(dir.path())?;
    fs::write(dir.path().join("older.md"), "")?;
    let older = commit(&repo, "refs/heads/older", "older", &[])?;
    commit(&repo, "HEAD", "in", &[first, older])?;
    let found = super::probes(&[dir.path().display().to_string()]);
    let roots: Vec<&[String]> =
        found.iter().map(|probe| probe.roots.as_slice()).collect();
    assert_eq!(roots, [[first.to_string()]]);
    Ok(())
}

#[test]
fn only_the_top_of_a_repository_with_a_commit_is_probed() -> anyhow::Result<()>
{
    let dir = tempfile::tempdir()?;
    let at = fs::canonicalize(dir.path())?;
    let (repo, _) = repository(&at.join("work"))?;
    repo.remote("origin", " https://example.test/owner/work.git")?;
    Repository::init(at.join("empty"))?;
    let paths = ["work", "work/inner", "work/.git", "empty", "missing"]
        .map(|path| at.join(path).display().to_string());
    let found: Vec<(String, Option<String>)> = super::probes(&paths)
        .into_iter()
        .map(|probe| (probe.path, probe.remote))
        .collect();
    assert_eq!(
        found,
        [(
            at.join("work").display().to_string(),
            Some(String::from("https://example.test/owner/work.git"))
        )]
    );
    Ok(())
}

#[test]
fn a_checkout_s_state_reads_its_commit_branch_upstream_distance_and_changes()
-> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let (repo, first) = tracking(dir.path())?;
    let level = super::status(dir.path());
    assert!(level.as_ref().is_some_and(|state| state.is_level("main")));
    assert_eq!(
        super::status(&dir.path().join("inner")),
        level,
        "a folder inside the checkout reads the checkout's state"
    );

    fs::write(dir.path().join("README.md"), "ahead")?;
    let ahead = commit(&repo, "HEAD", "ahead", &[first])?;
    fs::write(dir.path().join("new.rs"), "")?;
    fs::write(dir.path().join("inner/kept"), "edited")?;
    assert_eq!(
        super::status(dir.path()),
        Some(Checkout {
            commit: Some(ahead.to_string()),
            branch: Some(String::from("main")),
            upstream: Some(Upstream {
                name: String::from("origin/main"),
                distance: Some(Distance {
                    ahead: 1,
                    behind: 0
                }),
            }),
            changed: 2,
        })
    );

    repo.find_reference("refs/remotes/origin/main")?.delete()?;
    assert_eq!(
        super::status(dir.path()).map(|state| state.to_string()),
        Some(String::from("main...origin/main [gone]"))
    );
    Ok(())
}

#[test]
fn ignored_files_are_not_changes() -> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    fs::create_dir_all(dir.path())?;
    fs::write(dir.path().join(".gitignore"), "*.tmp\n")?;
    repository(dir.path())?;
    fs::write(dir.path().join("scratch.tmp"), "")?;
    assert_eq!(
        super::status(dir.path()).map(|state| state.changed),
        Some(0)
    );
    Ok(())
}

#[test]
fn a_detached_checkout_has_no_branch_and_an_unborn_one_no_commit()
-> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let (repo, first) = repository(&dir.path().join("detached"))?;
    repo.set_head_detached(first)?;
    assert_eq!(
        super::status(&dir.path().join("detached")),
        Some(Checkout {
            commit: Some(first.to_string()),
            ..Checkout::default()
        })
    );

    let mut options = git2::RepositoryInitOptions::new();
    options.initial_head("main");
    Repository::init_opts(dir.path().join("unborn"), &options)?;
    assert_eq!(
        super::status(&dir.path().join("unborn")),
        Some(Checkout {
            branch: Some(String::from("main")),
            ..Checkout::default()
        })
    );
    assert_eq!(super::status(&dir.path().join("missing")), None);
    Ok(())
}

#[test]
fn origin_s_default_branch_reads_from_its_symbolic_ref() -> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let (repo, first) = tracking(dir.path())?;
    assert_eq!(super::origin_default(dir.path()).as_deref(), Some("main"));
    repo.reference("refs/remotes/upstream/trunk", first, true, "fetched")?;
    repo.reference_symbolic(
        "refs/remotes/origin/HEAD",
        "refs/remotes/upstream/trunk",
        true,
        "moved",
    )?;
    assert_eq!(super::origin_default(dir.path()), None);
    repo.find_reference("refs/remotes/origin/HEAD")?.delete()?;
    assert_eq!(super::origin_default(dir.path()), None);
    Ok(())
}

#[test]
fn a_clone_checks_out_the_remote_s_default_branch_tracking_origin()
-> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let origin = dir.path().join("origin");
    let (_, first) = repository(&origin)?;
    let copy = dir.path().join("copy");
    super::clone(&origin.display().to_string(), &copy)?;
    assert!(copy.join("inner/kept").is_file());
    assert_eq!(super::origin_default(&copy).as_deref(), Some("main"));
    let state = super::status(&copy);
    assert_eq!(
        state.as_ref().and_then(|found| found.commit.clone()),
        Some(first.to_string())
    );
    assert!(state.is_some_and(|found| found.is_level("main")));
    Ok(())
}

#[test]
fn a_clone_that_cannot_reach_its_remote_says_why() -> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let missing = dir.path().join("missing").display().to_string();
    let failed = super::clone(&missing, &dir.path().join("copy"));
    assert!(
        matches!(&failed, Err(vcs::Error::Failed(said)) if said.starts_with("clone: ")),
        "{failed:?}"
    );
    Ok(())
}
