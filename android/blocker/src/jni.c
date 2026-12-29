/* Passes the calls of engine/BlockEngine.kt on to lib.rs. Texts cross as UTF-8 bytes that end in a zero. */
#include <jni.h>
#include <stdbool.h>
#include <string.h>

extern bool blocker_build(const char *lists, const char *into);
extern void *blocker_open(const char *rules, const char *resources);
extern char *blocker_check(const void *engine, const char *url, const char *page, const char *kind, const char *method);
extern char *blocker_page(const void *engine, const char *url);
extern char *blocker_hide(const void *engine, const char *classes, const char *ids, const char *except);
extern void blocker_free(char *text);
extern void blocker_close(void *engine);

#define NATIVE(type, name) JNIEXPORT type JNICALL Java_com_gfgroyal_mediadownloader_engine_BlockEngine_##name
#define TAKE(text) jbyte *text##_ = (*env)->GetByteArrayElements(env, text, NULL)
#define LEAVE(text) if (text##_) (*env)->ReleaseByteArrayElements(env, text, text##_, JNI_ABORT)
#define CHARS(text) ((const char *) text##_)

static jbyteArray answer(JNIEnv *env, char *text) {
    jsize length = (jsize) strlen(text);
    jbyteArray bytes = (*env)->NewByteArray(env, length);
    if (bytes) (*env)->SetByteArrayRegion(env, bytes, 0, length, (const jbyte *) text);
    blocker_free(text);
    return bytes;
}

NATIVE(jboolean, build)(JNIEnv *env, jclass self, jbyteArray lists, jbyteArray into) {
    TAKE(lists); TAKE(into);
    jboolean done = lists_ && into_ && blocker_build(CHARS(lists), CHARS(into));
    LEAVE(lists); LEAVE(into);
    return done;
}

NATIVE(jlong, open)(JNIEnv *env, jclass self, jbyteArray rules, jbyteArray resources) {
    TAKE(rules); TAKE(resources);
    void *engine = rules_ && resources_ ? blocker_open(CHARS(rules), CHARS(resources)) : NULL;
    LEAVE(rules); LEAVE(resources);
    return (jlong) engine;
}

NATIVE(jbyteArray, check)(JNIEnv *env, jclass self, jlong engine, jbyteArray url, jbyteArray page, jbyteArray kind,
                          jbyteArray method) {
    TAKE(url); TAKE(page); TAKE(kind); TAKE(method);
    char *text = blocker_check((void *) engine, CHARS(url), CHARS(page), CHARS(kind), CHARS(method));
    LEAVE(url); LEAVE(page); LEAVE(kind); LEAVE(method);
    return answer(env, text);
}

NATIVE(jbyteArray, page)(JNIEnv *env, jclass self, jlong engine, jbyteArray url) {
    TAKE(url);
    char *text = blocker_page((void *) engine, CHARS(url));
    LEAVE(url);
    return answer(env, text);
}

NATIVE(jbyteArray, hide)(JNIEnv *env, jclass self, jlong engine, jbyteArray classes, jbyteArray ids, jbyteArray except) {
    TAKE(classes); TAKE(ids); TAKE(except);
    char *text = blocker_hide((void *) engine, CHARS(classes), CHARS(ids), CHARS(except));
    LEAVE(classes); LEAVE(ids); LEAVE(except);
    return answer(env, text);
}

NATIVE(void, close)(JNIEnv *env, jclass self, jlong engine) {
    blocker_close((void *) engine);
}
