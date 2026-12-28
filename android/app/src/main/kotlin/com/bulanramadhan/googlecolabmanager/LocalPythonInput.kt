package com.bulanramadhan.googlecolabmanager

/**
 * Synchronous bridge exposed to Chaquopy. The callback blocks the Python worker
 * while Flutter presents a native input dialog, then returns the entered text.
 */
object LocalPythonInput {
    @Volatile
    private var requester: ((String) -> String)? = null

    fun setRequester(callback: ((String) -> String)?) {
        requester = callback
    }

    @JvmStatic
    fun readLine(prompt: String): String {
        val callback = requester
            ?: throw IllegalStateException("The app input handler is not available.")
        return callback(prompt)
    }
}
