package com.gfgroyal.mediadownloader.data

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Encrypts what is written to storage; each piece is bound to its label, so one can't stand in for another. */
interface Seal {
    fun seal(plain: ByteArray, label: String): ByteArray
    /** Throws GeneralSecurityException for data that is damaged, or was sealed with another key or label. */
    fun open(sealed: ByteArray, label: String): ByteArray
}

/** A [Seal] whose key is made on first use and never leaves Android's keystore. */
class KeystoreSeal(private val alias: String) : Seal {
    override fun seal(plain: ByteArray, label: String): ByteArray {
        val cipher = Cipher.getInstance(CIPHER).apply {
            init(Cipher.ENCRYPT_MODE, key())
            updateAAD(label.toByteArray())
        }
        return cipher.iv + cipher.doFinal(plain)
    }

    override fun open(sealed: ByteArray, label: String): ByteArray {
        if (sealed.size < IV_BYTES) throw GeneralSecurityException("the file is damaged")
        val cipher = Cipher.getInstance(CIPHER).apply {
            init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, sealed, 0, IV_BYTES))
            updateAAD(label.toByteArray())
        }
        return cipher.doFinal(sealed, IV_BYTES, sealed.size - IV_BYTES)
    }

    @Synchronized private fun key(): SecretKey {
        val store = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE).run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build())
            generateKey()
        }
    }

    private companion object {
        const val KEYSTORE = "AndroidKeyStore"
        const val CIPHER = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
    }
}
