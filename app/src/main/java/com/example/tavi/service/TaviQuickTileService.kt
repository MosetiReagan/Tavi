package com.example.tavi.service

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import androidx.annotation.RequiresApi
import com.example.tavi.MainActivity

@RequiresApi(Build.VERSION_CODES.N)
class TaviQuickTileService : TileService() {

    override fun onStartListening() {
        super.onStartListening()
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
            updateTile()
        }
    }

    override fun onClick() {
        super.onClick()
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra("EXTRA_FROM_ASSISTANT_INVOCATION", true)
        }
        if (isLocked) {
            unlockAndRun {
                launchAssistant(intent)
            }
        } else {
            launchAssistant(intent)
        }
    }

    private fun launchAssistant(intent: Intent) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            val pendingIntent = PendingIntent.getActivity(
                this, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            startActivityAndCollapse(pendingIntent)
        } else {
            launchOnOlderAndroid(intent)
        }
    }

    // The PendingIntent overload is only available from Android 14 onward.
    @SuppressLint("StartActivityAndCollapseDeprecated")
    @Suppress("DEPRECATION")
    private fun launchOnOlderAndroid(intent: Intent) {
        startActivityAndCollapse(intent)
    }
}
