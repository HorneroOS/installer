// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef HORNEROUSYSTEM_PAGE_H
#define HORNEROUSYSTEM_PAGE_H

#include "HorneroSystemConfig.h"

#include <QWidget>

class QCheckBox;
class QComboBox;
class QLabel;
class QPushButton;
class QToolButton;

class HorneroSystemPage : public QWidget
{
    Q_OBJECT
public:
    explicit HorneroSystemPage( HorneroSystemConfig* config, QWidget* parent = nullptr );
    void syncToConfig();

Q_SIGNALS:
    void changed();

private:
    HorneroSystemConfig* m_config;
    QLabel* m_hardwareBanner;
    QPushButton* m_applyRecommendation;

    QComboBox* m_edition;
    QLabel* m_editionDescription;
    QComboBox* m_compositor;
    QCheckBox* m_developerCapability;

    QComboBox* m_personality;
    QComboBox* m_starterNest;
    QLabel* m_nestDescription;

    QComboBox* m_perfProfile;
    QLabel* m_perfDescription;

    QCheckBox* m_wsMinimal;
    QCheckBox* m_wsEveryday;
    QCheckBox* m_wsWorkProductivity;
    QCheckBox* m_wsSoftwareDev;
    QCheckBox* m_wsAiNative;
    QCheckBox* m_wsCreativeStudio;
    QCheckBox* m_wsMusicAudio;
    QCheckBox* m_wsGaming;
    QCheckBox* m_wsEducationResearch;

    QCheckBox* m_extBase;
    QCheckBox* m_extDeveloper;
    QCheckBox* m_extStudio;
    QCheckBox* m_extGaming;
    QCheckBox* m_extOptional;

    QCheckBox* m_steam;
    QCheckBox* m_lutris;
    QCheckBox* m_heroic;
    QCheckBox* m_epic;
    QCheckBox* m_proprietaryConsent;

    QToolButton* m_advancedToggle;
    QWidget* m_advancedPanel;

    QComboBox* m_provider;
    QComboBox* m_primary;
    QComboBox* m_fallback;
    QComboBox* m_bootloader;
    QCheckBox* m_snapshots;
    QCheckBox* m_eacMode;
    QComboBox* m_swap;
    QCheckBox* m_bluetooth;
    QCheckBox* m_timesyncd;
    QCheckBox* m_offline;

    QLabel* m_note;
    QLabel* m_error;
};

#endif
