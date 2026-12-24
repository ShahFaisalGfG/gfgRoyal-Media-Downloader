package com.gfgroyal.mediadownloader.core

import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.PublicKey
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

/*
 * The release signature on update manifests (`gfgmd/utils/signature.py`): ECDSA P-256 over SHA-256,
 * the .sig file holding the raw r||s value (64 bytes) in base64, and the public keys as the PEM text
 * `openssl ec -pubout` prints. Java's own crypto checks it, so nothing extra is bundled.
 */

/** A key or signature that can't be used. */
class SignatureError(message: String) : Exception(message)

// DER header of a P-256 SubjectPublicKeyInfo; the 65 bytes after it are 0x04 || X || Y.
private val SPKI_P256_PREFIX = "3059301306072a8648ce3d020106082a8648ce3d030107034200".chunked(2).map { it.toInt(16).toByte() }.toByteArray()
private const val POINT_SIZE = 32
private const val SIGNATURE_SIZE = 2 * POINT_SIZE

/** The P-256 public key in PEM (SubjectPublicKeyInfo) form; anything else throws SignatureError. */
fun publicKey(pem: String): PublicKey {
    val body = pem.trim().lines().map { it.trim() }.filter { it.isNotEmpty() && "-----" !in it }.joinToString("")
    val der = try {
        Base64.getDecoder().decode(body)
    } catch (error: IllegalArgumentException) {
        throw SignatureError("the public key is not valid base64: ${error.message}")
    }
    if (der.size != SPKI_P256_PREFIX.size + 1 + SIGNATURE_SIZE || !der.copyOf(SPKI_P256_PREFIX.size).contentEquals(SPKI_P256_PREFIX) ||
        der[SPKI_P256_PREFIX.size] != 0x04.toByte()
    ) {
        throw SignatureError("the public key is not an uncompressed P-256 key")
    }
    return try {
        KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(der))
    } catch (error: GeneralSecurityException) {
        throw SignatureError("the public key can't be used: ${error.message}")
    }
}

/** The raw r || s signature in a .sig file (base64 text, surrounding whitespace allowed). */
fun decodeSignature(text: String): ByteArray {
    val raw = try {
        Base64.getDecoder().decode(text.trim())
    } catch (error: IllegalArgumentException) {
        throw SignatureError("the signature is not valid base64: ${error.message}")
    }
    if (raw.size != SIGNATURE_SIZE) throw SignatureError("the signature has ${raw.size} bytes, not $SIGNATURE_SIZE")
    return raw
}

/**
 * True when [signature] (the .sig file's text) signs [data] under one of [publicKeys] (PEM). Several keys
 * are accepted so a key can be replaced. A malformed signature or key throws SignatureError; a valid
 * one that doesn't match is false.
 */
fun verifySignature(data: ByteArray, signature: String, publicKeys: List<String>): Boolean {
    val der = toDer(decodeSignature(signature))
    return publicKeys.map(::publicKey).any { key ->
        try {
            java.security.Signature.getInstance("SHA256withECDSA").run {
                initVerify(key)
                update(data)
                verify(der)
            }
        } catch (error: java.security.SignatureException) {
            false
        }
    }
}

/** r || s as the DER SEQUENCE of two INTEGERs that Java's ECDSA expects. */
private fun toDer(raw: ByteArray): ByteArray {
    fun integer(bytes: ByteArray): ByteArray {
        val value = BigInteger(1, bytes).toByteArray() // minimal, with a leading zero when the top bit is set
        return byteArrayOf(0x02, value.size.toByte()) + value
    }
    val body = integer(raw.copyOfRange(0, POINT_SIZE)) + integer(raw.copyOfRange(POINT_SIZE, SIGNATURE_SIZE))
    return ByteArrayOutputStream().apply {
        write(0x30)
        write(body.size)
        write(body)
    }.toByteArray()
}
