// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef HORNEROUSYSTEM_CONFIG_H
#define HORNEROUSYSTEM_CONFIG_H

#include <QObject>
#include <QString>
#include <QStringList>
#include <QVariantMap>

class HorneroSystemConfig : public QObject
{
    Q_OBJECT
public:
    explicit HorneroSystemConfig( QObject* parent = nullptr );

    void setConfigurationMap( const QVariantMap& map );

    QString selectionPath() const { return m_selectionPath; }
    QStringList kernelProviders() const { return m_kernelProviders; }
    QStringList kernels() const { return m_kernels; }
    QStringList performanceProfiles() const { return m_performanceProfiles; }
    QStringList gamingLaunchers() const { return m_gamingLaunchers; }
    QStringList editions() const { return m_editions; }
    QStringList compositors() const { return m_compositors; }
    QStringList personalities() const { return m_personalities; }
    QStringList starterNests() const { return m_starterNests; }
    QStringList extensionProfiles() const { return m_extensionProfiles; }
    QStringList workstationProfiles() const { return m_workstationProfiles; }
    int espMiB() const;

    void setEdition( const QString& value ) { m_edition = value; Q_EMIT validityChanged(); }
    void setCompositor( const QString& value ) { m_compositor = value; Q_EMIT validityChanged(); }
    void setDeveloperCapability( bool value ) { m_developerCapability = value; Q_EMIT validityChanged(); }
    void setSnapshots( bool value ) { m_snapshots = value; Q_EMIT validityChanged(); }
    void setPersonality( const QString& value ) { m_personality = value; Q_EMIT validityChanged(); }
    void setStarterNest( const QString& value ) { m_starterNest = value; Q_EMIT validityChanged(); }
    void setSelectedExtensionProfiles( const QStringList& value ) { m_selectedExtensionProfiles = value; Q_EMIT validityChanged(); }
    void setSelectedWorkstationProfiles( const QStringList& value ) { m_selectedWorkstationProfiles = value; Q_EMIT validityChanged(); }
    void setKernelProvider( const QString& value ) { m_kernelProvider = value; Q_EMIT validityChanged(); }
    void setPrimaryKernel( const QString& value ) { m_primaryKernel = value; Q_EMIT validityChanged(); }
    void setFallbackKernel( const QString& value ) { m_fallbackKernel = value; Q_EMIT validityChanged(); }
    void setPerformanceProfile( const QString& value ) { m_performanceProfile = value; Q_EMIT validityChanged(); }
    void setBootloader( const QString& value ) { m_bootloader = value; Q_EMIT validityChanged(); }
    void setEacMode( const QString& value ) { m_eacMode = value; Q_EMIT validityChanged(); }
    void setSwap( const QString& value ) { m_swap = value; Q_EMIT validityChanged(); }
    void setBluetooth( bool value ) { m_bluetooth = value; Q_EMIT validityChanged(); }
    void setTimesyncd( bool value ) { m_timesyncd = value; Q_EMIT validityChanged(); }
    void setSelectedLaunchers( const QStringList& value ) { m_selectedLaunchers = value; Q_EMIT validityChanged(); }
    void setProprietaryConsent( bool value ) { m_proprietaryConsent = value; Q_EMIT validityChanged(); }
    void setOffline( bool value ) { m_offline = value; Q_EMIT validityChanged(); }

    QString edition() const { return m_edition; }
    QString compositor() const { return m_compositor; }
    bool developerCapability() const { return m_developerCapability; }
    bool snapshots() const { return m_snapshots; }
    QString personality() const { return m_personality; }
    QString starterNest() const { return m_starterNest; }
    QStringList selectedExtensionProfiles() const { return m_selectedExtensionProfiles; }
    QStringList selectedWorkstationProfiles() const { return m_selectedWorkstationProfiles; }
    bool offline() const { return m_offline; }

    QString firmware() const;  // "uefi" when /sys/firmware/efi exists, else "bios"
    bool hasTpm2() const;
    QString secureBootStatus() const;
    bool hasWindowsDualBoot() const;
    QString cpuVendor() const;
    QString cpuIsaLevel() const;
    int ramGiB() const;
    QString hardwareSummary( bool spanish = false ) const;
    QString recommendedKernelProviderForEdition( const QString& edition ) const;
    QString recommendedPrimaryKernelForEdition( const QString& edition ) const;
    QString recommendedFallbackKernel() const;
    QString recommendedPerformanceProfileForEdition( const QString& edition ) const;

    static bool isCachyosKernel( const QString& kernel );
    bool isDefaultSelection() const;
    bool isValid() const;
    QString errorString() const;
    bool writeSelection() const;
    void storeBootloaderGlobal() const;

Q_SIGNALS:
    void validityChanged();

private:
    QString m_selectionPath = QStringLiteral( "/run/hornero-installer/system-selection.json" );
    QStringList m_kernelProviders = {
        QStringLiteral( "arch-official" ),
        QStringLiteral( "cachyos" ),
    };
    QStringList m_kernels = {
        QStringLiteral( "linux" ),
        QStringLiteral( "linux-lts" ),
        QStringLiteral( "linux-zen" ),
        QStringLiteral( "linux-hardened" ),
        QStringLiteral( "linux-cachyos" ),
        QStringLiteral( "linux-cachyos-lts" ),
        QStringLiteral( "linux-cachyos-bore" ),
        QStringLiteral( "linux-cachyos-hardened" ),
        QStringLiteral( "linux-cachyos-eac" ),
    };
    QStringList m_performanceProfiles = {
        QStringLiteral( "balanced" ),
        QStringLiteral( "performance" ),
        QStringLiteral( "development" ),
        QStringLiteral( "studio" ),
        QStringLiteral( "gaming" ),
        QStringLiteral( "competitive-gaming" ),
        QStringLiteral( "battery" ),
    };
    QStringList m_gamingLaunchers = {
        QStringLiteral( "steam" ),
        QStringLiteral( "lutris" ),
        QStringLiteral( "heroic-games-launcher" ),
        QStringLiteral( "epic-games-launcher" ),
    };
    QStringList m_editions = {
        QStringLiteral( "desktop" ),
        QStringLiteral( "studio" ),
        QStringLiteral( "gaming" ),
        QStringLiteral( "server" ),
        QStringLiteral( "agents" ),
    };
    QStringList m_compositors = {
        QStringLiteral( "hyprland" ),
        QStringLiteral( "niri" ),
    };
    QStringList m_personalities = {
        QStringLiteral( "signal" ),
        QStringLiteral( "cozy" ),
        QStringLiteral( "kawaii" ),
        QStringLiteral( "quiet" ),
        QStringLiteral( "neo" ),
        QStringLiteral( "arcade" ),
    };
    QStringList m_starterNests = {
        QStringLiteral( "signal-night" ),
        QStringLiteral( "cozy-desktop" ),
        QStringLiteral( "kawaii-desktop" ),
        QStringLiteral( "professional-light" ),
        QStringLiteral( "studio" ),
        QStringLiteral( "gaming" ),
    };
    QStringList m_extensionProfiles = {
        QStringLiteral( "base-graphical" ),
        QStringLiteral( "developer" ),
        QStringLiteral( "studio" ),
        QStringLiteral( "gaming" ),
        QStringLiteral( "optional" ),
    };
    QStringList m_workstationProfiles = {
        QStringLiteral( "minimal" ),
        QStringLiteral( "everyday-desktop" ),
        QStringLiteral( "work-productivity" ),
        QStringLiteral( "software-development" ),
        QStringLiteral( "ai-native-workstation" ),
        QStringLiteral( "creative-studio" ),
        QStringLiteral( "music-audio-production" ),
        QStringLiteral( "gaming" ),
        QStringLiteral( "education-research" ),
    };

    QString m_edition = QStringLiteral( "desktop" );
    QString m_compositor = QStringLiteral( "hyprland" );
    bool m_developerCapability = false;
    bool m_snapshots = false;
    QString m_personality = QStringLiteral( "signal" );
    QString m_starterNest = QStringLiteral( "signal-night" );
    QStringList m_selectedExtensionProfiles = { QStringLiteral( "base-graphical" ) };
    QStringList m_selectedWorkstationProfiles;

    QString m_kernelProvider = QStringLiteral( "arch-official" );
    QString m_primaryKernel = QStringLiteral( "linux" );
    QString m_fallbackKernel;
    QString m_performanceProfile = QStringLiteral( "balanced" );
    QString m_bootloader = QStringLiteral( "grub" );
    QString m_eacMode = QStringLiteral( "standard" );
    QString m_swap = QStringLiteral( "none" );
    bool m_bluetooth = true;
    bool m_timesyncd = true;
    QStringList m_selectedLaunchers;
    bool m_proprietaryConsent = false;
    bool m_offline = false;
};

#endif
