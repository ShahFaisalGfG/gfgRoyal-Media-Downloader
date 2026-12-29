//! What the app calls of adblock-rust. `jni.c` passes these functions on to `engine/BlockEngine.kt`.
//!
//! Texts are UTF-8 and end in a zero. A text that is returned is freed with `blocker_free`. Nothing here may
//! unwind into Java, so a failure inside the engine becomes "nothing to block".

use std::collections::HashSet;
use std::ffi::{c_char, CStr, CString};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::{error::Error, fs, ptr};

use adblock::lists::{FilterSet, ParseOptions};
use adblock::request::Request;
use adblock::resources::{PermissionMask, Resource};
use adblock::Engine;

/// Lists whose name starts like this are uBlock Origin's own, which may use its scripts that need trust.
const TRUSTED: &str = "ublock-";
/// What `blocker_check` answers for a request that is stopped without a stand-in.
const BLOCKED: &str = "-";

unsafe fn text<'a>(from: *const c_char) -> &'a str {
    if from.is_null() { "" } else { CStr::from_ptr(from).to_str().unwrap_or("") }
}

fn hand_over(text: String) -> *mut c_char {
    CString::new(text).unwrap_or_default().into_raw()
}

fn safely<T>(otherwise: T, work: impl FnOnce() -> T) -> T {
    catch_unwind(AssertUnwindSafe(work)).unwrap_or(otherwise)
}

fn build(lists: &str, into: &str) -> Result<(), Box<dyn Error>> {
    let mut filters = FilterSet::new(false);
    for entry in fs::read_dir(lists)? {
        let path = entry?.path();
        let mut options = ParseOptions::default();
        if path.file_name().is_some_and(|name| name.to_string_lossy().starts_with(TRUSTED)) {
            options.permissions = PermissionMask::from_bits(1);
        }
        filters.add_filter_list(fs::read_to_string(&path)?, options);
    }
    fs::write(into, Engine::new_with_filter_set(filters).serialize())?;
    Ok(())
}

fn open(rules: &str, resources: &str) -> Result<Engine, Box<dyn Error>> {
    let mut engine = Engine::new_with_filter_set(FilterSet::new(false));
    engine.deserialize(&fs::read(rules)?).map_err(|error| format!("{error:?}"))?;
    let resources: Vec<Resource> = serde_json::from_str(&fs::read_to_string(resources)?)?;
    engine.use_resources(resources);
    Ok(engine)
}

/// Read the lists of a folder and write them as one file that opens fast. False when that can't be done.
#[no_mangle]
pub unsafe extern "C" fn blocker_build(lists: *const c_char, into: *const c_char) -> bool {
    safely(false, || build(text(lists), text(into)).is_ok())
}

/// An engine with the rules of such a file, and the scripts and stand-ins they name; null when they can't be read.
#[no_mangle]
pub unsafe extern "C" fn blocker_open(rules: *const c_char, resources: *const c_char) -> *mut Engine {
    safely(ptr::null_mut(), || open(text(rules), text(resources)).map_or(ptr::null_mut(), |engine| Box::into_raw(Box::new(engine))))
}

/// "" lets a request pass, "-" stops it, and anything else is the data: address of what to answer instead.
#[no_mangle]
pub unsafe extern "C" fn blocker_check(engine: *const Engine, url: *const c_char, page: *const c_char, kind: *const c_char, method: *const c_char) -> *mut c_char {
    hand_over(safely(String::new(), || {
        let Ok(request) = Request::new(text(url), text(page), text(kind), text(method)) else { return String::new() };
        let answer = (*engine).check_network_request(&request);
        if answer.should_block() { answer.redirect.unwrap_or_else(|| BLOCKED.into()) } else { String::new() }
    }))
}

/// What a page needs, as JSON: the selectors to `hide`, the `script` to run before its own, whether general
/// rules apply (`general`), and the ones that don't (`except`).
#[no_mangle]
pub unsafe extern "C" fn blocker_page(engine: *const Engine, url: *const c_char) -> *mut c_char {
    hand_over(safely(String::new(), || {
        let page = (*engine).url_cosmetic_resources(text(url));
        serde_json::json!({
            "hide": page.hide_selectors, "script": page.injected_script,
            "general": !page.generichide, "except": page.exceptions,
        }).to_string()
    }))
}

/// The selectors of the general rules about these classes and IDs, one per line. Each argument has one per line too.
#[no_mangle]
pub unsafe extern "C" fn blocker_hide(engine: *const Engine, classes: *const c_char, ids: *const c_char, except: *const c_char) -> *mut c_char {
    hand_over(safely(String::new(), || {
        let except: HashSet<String> = text(except).lines().map(str::to_owned).collect();
        (*engine).hidden_class_id_selectors(text(classes).lines(), text(ids).lines(), &except).join("\n")
    }))
}

#[no_mangle]
pub unsafe extern "C" fn blocker_free(text: *mut c_char) {
    if !text.is_null() {
        drop(CString::from_raw(text));
    }
}

#[no_mangle]
pub unsafe extern "C" fn blocker_close(engine: *mut Engine) {
    if !engine.is_null() {
        drop(Box::from_raw(engine));
    }
}
