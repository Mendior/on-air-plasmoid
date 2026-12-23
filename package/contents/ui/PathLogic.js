/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Turning what someone typed into a settings field into a path both roads
// agree on. There are two of them and they disagree by default: the shell
// resolves a relative path against the working directory and quietly
// succeeds, while Qt reads "file://" + a relative path as a HOST plus a path
// (measured: "Music/OnAir" becomes host "music", path "/OnAir"). So the
// downloads land somewhere real and the library page that lists them stays
// empty, with nothing on screen to explain why.
.pragma library
// Old recordings end with the time. New ones also name the originating
// widget. A music download with its own notes must keep them.
function recordingTrackList(path) {
    const name = path.slice(path.lastIndexOf("/") + 1)
    if (!/^REC .+ \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d(?:\.\d{3}-\d+)?\.(?:mp3|aac|ogg|opus|flac|mka|wav)$/.test(name))
        return ""
    return `${path.slice(0, path.lastIndexOf("."))}.tracks.txt`
}

// Remove side files only after the audio was successfully removed.
function deleteLibraryFile(path, quote) {
    if (path?.[0] !== "/" || path.lastIndexOf(".") <= path.lastIndexOf("/") + 1) return ""
    const audio = quote(path)
    const tracks = recordingTrackList(path)
    if (tracks) return `rm -f -- ${audio} && rm -f -- ${quote(tracks)}`
    const stem = path.slice(0, path.lastIndexOf("."))
    const slash = stem.lastIndexOf("/")
    const cover = `${stem.slice(0, slash)}/.covers${stem.slice(slash)}`
    return "rm -f -- " + audio + " && for e in jpg jpeg png webp; do rm -f -- "
           + quote(stem) + ".\"$e\" " + quote(cover) + ".\"$e\"; done"
}

// An absolute directory, or "" when there is nothing usable to anchor to.
// home is the expanded home directory, "" if even that could not be resolved.
function absoluteDir(conf, home) {
    var s = String(conf || "").trim()
    var h = String(home || "").replace(/\/+$/, "")
    if (s === "") return ""

    // The settings placeholder suggests "~/Music/...", so the tilde is the
    // form people actually type. Without expansion the download lands in a
    // directory literally named "~".
    if (s === "~") return h
    if (s.indexOf("~/") === 0) return h === "" ? "" : h + s.substring(1)

    // $HOME reads as a path to a person and as a variable to nobody here —
    // these strings never reach a shell unquoted, so it would stay literal.
    if (s === "$HOME") return h
    if (s.indexOf("$HOME/") === 0) return h === "" ? "" : h + s.substring(5)

    if (s.charAt(0) === "/") return s.replace(/\/+$/, "") || "/"

    // Still relative. Anchor it where the shell would have: plasmashell runs
    // from the home directory, so this keeps the two roads pointing at the
    // same place instead of only one of them working.
    return h === "" ? "" : h + "/" + s.replace(/\/+$/, "")
}

// Whether files can be saved in this folder, asked of the shell: exit 0 when
// they can, 1 when not. A folder not made yet is fine when the nearest one
// that does exist lets it be made. Only looks; nothing is created.
function folderCheckCommand(path, quote, seq) {
    const dir = String(path || "")
    if (dir.charAt(0) !== "/") return ""
    return ": FOLDER_CHECK " + seq + "; d=" + quote(dir) + "; "
        + "while [ ! -e \"$d\" ] && [ ! -L \"$d\" ]; do d=${d%/*}; [ -n \"$d\" ] || d=/; done; "
        + "[ -d \"$d\" ] && [ -w \"$d\" ] && [ -x \"$d\" ]"
}

// A file:// URL from StandardPaths as a plain path, "" for anything else.
function localPath(url) {
    var s = String(url || "")
    return s.indexOf("file://") === 0 && s.length > 7 ? s.substring(7) : ""
}

// An absolute path as the file:// URL Qt itself writes for it, "" for
// anything that is not an absolute path.
//
// A file reaches the player by two roads. The folder model hands out
// QUrl::fromLocalFile, and code that knows only a file name has to build
// the URL from text. The two must come out as one string, because "is this
// the file that is playing" is asked by comparing them.
//
// What Qt escapes was measured on 6.12 by listing a folder holding one file
// per character: the control characters and " # % < > ? [ \ ] ^ ` { | }.
// Everything else stays as typed, space and every non-ASCII character
// tried included, and a url property reads such a string back unchanged.
function fileUrl(path) {
    var p = String(path || "")
    if (p.charAt(0) !== "/") return ""
    return "file://" + p.replace(/[\x00-\x1f\x7f"#%<>?\[\\\]^`{|}]/g, function(c) {
        var hex = c.charCodeAt(0).toString(16).toUpperCase()
        return "%" + (hex.length < 2 ? "0" : "") + hex
    })
}

// FolderListModel parses its decoded directory as a URL a second time.
function folderModelUrl(path) {
    return fileUrl(String(path || "").replace(/[%?#]/g, encodeURIComponent))
}

// The folder downloads go to when the field is left empty.
// musicUrl: StandardPaths' MusicLocation as a string; fallback: the base to
// use when there is none. Returns an absolute path ending in /OnAir.
// The settings page used to promise ~/Music/OnAir in grey while the files
// went to the desktop's own music folder, and that is Musik, Musiikki or
// Muusika on a desktop set up in another language. Both now ask this.
function defaultDir(musicUrl, fallback) {
    var base = localPath(musicUrl)
    return (base !== "" ? base : String(fallback || "")) + "/OnAir"
}

// A path as the settings hint shows it: home spelled "~".
function shownDir(path, home) {
    var p = String(path || "")
    var h = String(home || "").replace(/\/+$/, "")
    if (h === "") return p
    if (p === h) return "~"
    return p.indexOf(h + "/") === 0 ? "~" + p.substring(h.length) : p
}
