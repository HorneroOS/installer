// SPDX-License-Identifier: GPL-3.0-or-later
#include "HorneroSystemConfig.h"

#include "GlobalStorage.h"
#include "JobQueue.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTextStream>

#include <fcntl.h>
#include <unistd.h>

HorneroSystemConfig::HorneroSystemConfig( QObject* parent )
    : QObject( parent )
    , m_offline( QFileInfo::exists( QStringLiteral( "/run/hornero-installer/offline-mode" ) ) )
{
}

void
HorneroSystemConfig::setConfigurationMap( const QVariantMap& map )
{
    if ( map.contains( QStringLiteral( "selectionPath" ) ) )
    {
        m_selectionPath = map.value( QStringLiteral( "selectionPath" ) ).toString();
    }
    if ( map.contains( QStringLiteral( "kernelProviders" ) ) )
    {
        m_kernelProviders = map.value( QStringLiteral( "kernelProviders" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "kernels" ) ) )
    {
        m_kernels = map.value( QStringLiteral( "kernels" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "performanceProfiles" ) ) )
    {
        m_performanceProfiles = map.value( QStringLiteral( "performanceProfiles" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "gamingLaunchers" ) ) )
    {
        m_gamingLaunchers = map.value( QStringLiteral( "gamingLaunchers" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "editions" ) ) )
    {
        m_editions = map.value( QStringLiteral( "editions" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "compositors" ) ) )
    {
        m_compositors = map.value( QStringLiteral( "compositors" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "personalities" ) ) )
    {
        m_personalities = map.value( QStringLiteral( "personalities" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "starterNests" ) ) )
    {
        m_starterNests = map.value( QStringLiteral( "starterNests" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "extensionProfiles" ) ) )
    {
        m_extensionProfiles = map.value( QStringLiteral( "extensionProfiles" ) ).toStringList();
    }
    if ( map.contains( QStringLiteral( "workstationProfiles" ) ) )
    {
        m_workstationProfiles = map.value( QStringLiteral( "workstationProfiles" ) ).toStringList();
    }
    Q_EMIT validityChanged();
}

QString
HorneroSystemConfig::firmware() const
{
    return QDir( QStringLiteral( "/sys/firmware/efi" ) ).exists() ? QStringLiteral( "uefi" )
                                                                  : QStringLiteral( "bios" );
}

bool
HorneroSystemConfig::hasTpm2() const
{
    return QFileInfo::exists( QStringLiteral( "/dev/tpmrm0" ) )
        || QFileInfo::exists( QStringLiteral( "/dev/tpm0" ) );
}

QString
HorneroSystemConfig::secureBootStatus() const
{
    if ( firmware() != QStringLiteral( "uefi" ) )
    {
        return QStringLiteral( "unsupported" );
    }
    QDir efivars( QStringLiteral( "/sys/firmware/efi/efivars" ) );
    if ( !efivars.exists() )
    {
        return QStringLiteral( "unknown" );
    }
    const QStringList entries = efivars.entryList( QStringList{ QStringLiteral( "SecureBoot-*" ) }, QDir::Files );
    for ( const QString& entry : entries )
    {
        QFile f( efivars.filePath( entry ) );
        if ( f.open( QIODevice::ReadOnly ) )
        {
            const QByteArray bytes = f.read( 8 );
            if ( bytes.size() >= 5 )
            {
                return ( static_cast<unsigned char>( bytes.at( 4 ) ) == 1 ) ? QStringLiteral( "enabled" )
                                                                            : QStringLiteral( "disabled" );
            }
        }
    }
    return QStringLiteral( "unknown" );
}

bool
HorneroSystemConfig::hasWindowsDualBoot() const
{
    return QFileInfo::exists( QStringLiteral( "/boot/EFI/Microsoft/Boot/bootmgfw.efi" ) )
        || QFileInfo::exists( QStringLiteral( "/boot/efi/EFI/Microsoft/Boot/bootmgfw.efi" ) );
}

QString
HorneroSystemConfig::cpuVendor() const
{
    QFile file( QStringLiteral( "/proc/cpuinfo" ) );
    if ( !file.open( QIODevice::ReadOnly | QIODevice::Text ) )
    {
        return QStringLiteral( "x86_64" );
    }
    const QString text = QString::fromUtf8( file.read( 32768 ) );
    if ( text.contains( QStringLiteral( "AuthenticAMD" ) ) )
    {
        return QStringLiteral( "AMD" );
    }
    if ( text.contains( QStringLiteral( "GenuineIntel" ) ) )
    {
        return QStringLiteral( "Intel" );
    }
    return QStringLiteral( "x86_64" );
}

QString
HorneroSystemConfig::cpuIsaLevel() const
{
    QFile file( QStringLiteral( "/proc/cpuinfo" ) );
    if ( !file.open( QIODevice::ReadOnly | QIODevice::Text ) )
    {
        return QStringLiteral( "x86-64-baseline" );
    }
    const QString text = QString::fromUtf8( file.read( 32768 ) );
    const QStringList lines = text.split( QLatin1Char( '\n' ) );
    for ( const QString& line : lines )
    {
        if ( line.startsWith( QStringLiteral( "flags" ), Qt::CaseInsensitive ) )
        {
            const QStringList tokens = line.section( QLatin1Char( ':' ), 1 ).split( QLatin1Char( ' ' ), Qt::SkipEmptyParts );
            const bool hasV3 = tokens.contains( QStringLiteral( "avx2" ) )
                && tokens.contains( QStringLiteral( "bmi1" ) )
                && tokens.contains( QStringLiteral( "bmi2" ) )
                && tokens.contains( QStringLiteral( "fma" ) );
            const bool hasV4 = hasV3 && tokens.contains( QStringLiteral( "avx512f" ) );
            if ( hasV4 )
            {
                return QStringLiteral( "x86-64-v4" );
            }
            if ( hasV3 )
            {
                return QStringLiteral( "x86-64-v3" );
            }
            break;
        }
    }
    return QStringLiteral( "x86-64-baseline" );
}

int
HorneroSystemConfig::ramGiB() const
{
    QFile file( QStringLiteral( "/proc/meminfo" ) );
    if ( !file.open( QIODevice::ReadOnly | QIODevice::Text ) )
    {
        return 0;
    }
    const QString text = QString::fromUtf8( file.read( 4096 ) );
    const QStringList lines = text.split( QLatin1Char( '\n' ) );
    for ( const QString& line : lines )
    {
        if ( line.startsWith( QStringLiteral( "MemTotal:" ) ) )
        {
            const QStringList parts = line.split( QLatin1Char( ' ' ), Qt::SkipEmptyParts );
            if ( parts.size() >= 2 )
            {
                bool ok = false;
                const qint64 kb = parts.at( 1 ).toLongLong( &ok );
                if ( ok && kb > 0 )
                {
                    return static_cast<int>( ( kb + 524288 ) / 1048576 );
                }
            }
        }
    }
    return 0;
}

QString
HorneroSystemConfig::hardwareSummary( bool spanish ) const
{
    const QString fw = firmware().toUpper();
    const QString isa = cpuIsaLevel();
    const QString cpu = cpuVendor();
    const int ram = ramGiB();
    const QString tpm = hasTpm2() ? ( spanish ? QStringLiteral( "TPM 2.0 listo" ) : QStringLiteral( "TPM 2.0 ready" ) )
                                  : ( spanish ? QStringLiteral( "Sin TPM 2.0" ) : QStringLiteral( "No TPM 2.0" ) );
    const QString sb = secureBootStatus();
    if ( spanish )
    {
        return QStringLiteral( "Hardware detectado: CPU %1 (%2) · %3 GiB RAM · %4 · Secure Boot: %5 · %6" )
            .arg( cpu, isa )
            .arg( ram )
            .arg( fw, sb, tpm );
    }
    return QStringLiteral( "Detected hardware: %1 CPU (%2) · %3 GiB RAM · %4 · Secure Boot: %5 · %6" )
        .arg( cpu, isa )
        .arg( ram )
        .arg( fw, sb, tpm );
}

QString
HorneroSystemConfig::recommendedKernelProviderForEdition( const QString& edition ) const
{
    if ( !m_offline && edition == QStringLiteral( "gaming" )
         && firmware() == QStringLiteral( "uefi" )
         && ( cpuIsaLevel() == QStringLiteral( "x86-64-v3" ) || cpuIsaLevel() == QStringLiteral( "x86-64-v4" ) ) )
    {
        return QStringLiteral( "cachyos" );
    }
    return QStringLiteral( "arch-official" );
}

QString
HorneroSystemConfig::recommendedPrimaryKernelForEdition( const QString& edition ) const
{
    if ( m_offline )
    {
        return QStringLiteral( "linux" );
    }
    if ( edition == QStringLiteral( "gaming" ) )
    {
        if ( firmware() == QStringLiteral( "uefi" )
             && ( cpuIsaLevel() == QStringLiteral( "x86-64-v3" ) || cpuIsaLevel() == QStringLiteral( "x86-64-v4" ) ) )
        {
            return QStringLiteral( "linux-cachyos" );
        }
        return QStringLiteral( "linux-zen" );
    }
    if ( edition == QStringLiteral( "studio" ) )
    {
        return QStringLiteral( "linux" );
    }
    return QStringLiteral( "linux" );
}

QString
HorneroSystemConfig::recommendedFallbackKernel() const
{
    if ( m_offline )
    {
        return QString();
    }
    return QStringLiteral( "linux-lts" );
}

QString
HorneroSystemConfig::recommendedPerformanceProfileForEdition( const QString& edition ) const
{
    if ( edition == QStringLiteral( "studio" ) )
    {
        return QStringLiteral( "studio" );
    }
    if ( edition == QStringLiteral( "gaming" ) )
    {
        return QStringLiteral( "gaming" );
    }
    if ( m_developerCapability )
    {
        return QStringLiteral( "development" );
    }
    return QStringLiteral( "balanced" );
}

bool
HorneroSystemConfig::isCachyosKernel( const QString& kernel )
{
    return kernel.startsWith( QStringLiteral( "linux-cachyos" ) );
}

int
HorneroSystemConfig::espMiB() const
{
    const int count = m_fallbackKernel.isEmpty() ? 1 : 2;
    const int base = 1024;
    return base + 256 * ( count - 1 );
}

bool
HorneroSystemConfig::isDefaultSelection() const
{
    return m_edition == QStringLiteral( "desktop" )
        && m_compositor == QStringLiteral( "hyprland" )
        && !m_developerCapability
        && !m_snapshots
        && m_personality == QStringLiteral( "signal" )
        && m_starterNest == QStringLiteral( "signal-night" )
        && m_selectedExtensionProfiles == QStringList{ QStringLiteral( "base-graphical" ) }
        && m_selectedWorkstationProfiles.isEmpty()
        && m_kernelProvider == QStringLiteral( "arch-official" )
        && m_primaryKernel == QStringLiteral( "linux" )
        && m_fallbackKernel.isEmpty()
        && m_performanceProfile == QStringLiteral( "balanced" )
        && m_bootloader == QStringLiteral( "grub" )
        && m_eacMode == QStringLiteral( "standard" )
        && m_swap == QStringLiteral( "none" )
        && m_bluetooth
        && m_timesyncd
        && m_selectedLaunchers.isEmpty()
        && !m_proprietaryConsent
        && !m_offline;
}

bool
HorneroSystemConfig::isValid() const
{
    return errorString().isEmpty();
}

QString
HorneroSystemConfig::errorString() const
{
    if ( m_edition == QStringLiteral( "server" ) || m_edition == QStringLiteral( "agents" ) )
    {
        return tr( "Edition '%1' is marked Planned in the Hornero catalogue and cannot be installed yet." )
            .arg( m_edition );
    }
    if ( !m_editions.contains( m_edition ) )
    {
        return tr( "Unknown edition: %1" ).arg( m_edition );
    }
    if ( !m_compositors.contains( m_compositor ) )
    {
        return tr( "Unknown Wayland compositor: %1" ).arg( m_compositor );
    }
    if ( !m_personalities.contains( m_personality ) )
    {
        return tr( "Unknown visual personality: %1" ).arg( m_personality );
    }
    if ( !m_starterNests.contains( m_starterNest ) )
    {
        return tr( "Unknown starter Hornero Nest: %1" ).arg( m_starterNest );
    }
    for ( const auto& extProfile : m_selectedExtensionProfiles )
    {
        if ( !m_extensionProfiles.contains( extProfile ) )
        {
            return tr( "Unknown extension profile: %1" ).arg( extProfile );
        }
        if ( extProfile == QStringLiteral( "studio" ) && m_edition != QStringLiteral( "studio" ) )
        {
            return tr( "Studio Creative Extensions require the Studio edition." );
        }
        if ( extProfile == QStringLiteral( "gaming" ) && m_edition != QStringLiteral( "gaming" ) )
        {
            return tr( "Gaming Essentials Extensions require the Gaming edition." );
        }
    }
    for ( const auto& wsProfile : m_selectedWorkstationProfiles )
    {
        if ( !m_workstationProfiles.contains( wsProfile ) )
        {
            return tr( "Unknown workstation app bundle: %1" ).arg( wsProfile );
        }
    }
    if ( !m_kernelProviders.contains( m_kernelProvider ) )
    {
        return tr( "Unknown kernel provider: %1" ).arg( m_kernelProvider );
    }
    if ( !m_kernels.contains( m_primaryKernel ) )
    {
        return tr( "Unknown primary kernel: %1" ).arg( m_primaryKernel );
    }
    if ( m_kernelProvider == QStringLiteral( "arch-official" ) && isCachyosKernel( m_primaryKernel ) )
    {
        return tr( "Kernel provider 'arch-official' cannot install %1; switch provider to 'cachyos'." )
            .arg( m_primaryKernel );
    }
    if ( !m_fallbackKernel.isEmpty() )
    {
        if ( !m_kernels.contains( m_fallbackKernel ) )
        {
            return tr( "Unknown fallback kernel: %1" ).arg( m_fallbackKernel );
        }
        if ( m_fallbackKernel == m_primaryKernel )
        {
            return tr( "The fallback kernel must differ from the primary kernel." );
        }
        if ( m_kernelProvider == QStringLiteral( "arch-official" ) && isCachyosKernel( m_fallbackKernel ) )
        {
            return tr( "Kernel provider 'arch-official' cannot install fallback %1; switch provider to 'cachyos'." )
                .arg( m_fallbackKernel );
        }
    }
    if ( !m_performanceProfiles.contains( m_performanceProfile ) )
    {
        return tr( "Unknown performance profile: %1" ).arg( m_performanceProfile );
    }
    // Pre-partition gate: with Next blocked here, a non-qualifying
    // systemd-boot or EAC selection writes nothing at all.
    if ( m_bootloader == QStringLiteral( "systemd-boot" ) && firmware() != QStringLiteral( "uefi" ) )
    {
        return tr( "systemd-boot needs UEFI: this machine booted in legacy BIOS mode. "
                   "Choose GRUB or reboot the installer in UEFI mode." );
    }
    if ( m_eacMode == QStringLiteral( "eac-ready" ) )
    {
        if ( firmware() != QStringLiteral( "uefi" ) )
        {
            return tr( "Competitive Gaming / EAC Linux v2 mode requires UEFI firmware; "
                       "legacy BIOS mode is unsupported." );
        }
        if ( m_offline )
        {
            return tr( "Offline installation cannot enable Competitive Gaming / EAC Linux v2 mode; "
                       "reconnect to fetch upstream-signed CachyOS EAC packages." );
        }
        if ( m_primaryKernel != QStringLiteral( "linux-cachyos-eac" )
             && m_fallbackKernel != QStringLiteral( "linux-cachyos-eac" ) )
        {
            return tr( "Competitive Gaming / EAC Linux v2 mode requires linux-cachyos-eac "
                       "as primary or fallback kernel." );
        }
    }
    if ( m_offline && ( m_primaryKernel != QStringLiteral( "linux" ) || !m_fallbackKernel.isEmpty() ) )
    {
        return tr( "Offline installation only carries the default 'linux' kernel; "
                   "reconnect or keep the default kernel." );
    }
    for ( const auto& launcher : m_selectedLaunchers )
    {
        if ( !m_gamingLaunchers.contains( launcher ) )
        {
            return tr( "Unknown gaming launcher: %1" ).arg( launcher );
        }
        const bool isProprietary = ( launcher == QStringLiteral( "steam" )
                                     || launcher == QStringLiteral( "epic-games-launcher" ) );
        if ( isProprietary && !m_proprietaryConsent )
        {
            return tr( "Proprietary launcher '%1' requires explicit proprietary consent." ).arg( launcher );
        }
        if ( m_offline
             && ( launcher == QStringLiteral( "steam" ) || launcher == QStringLiteral( "lutris" ) ) )
        {
            return tr( "Offline installation cannot install online launcher '%1'." ).arg( launcher );
        }
    }
    return QString();
}

void
HorneroSystemConfig::storeBootloaderGlobal() const
{
    auto* storage = Calamares::JobQueue::instance()->globalStorage();
    if ( storage )
    {
        storage->insert( QStringLiteral( "hornero_bootloader" ), m_bootloader );
    }
}

bool
HorneroSystemConfig::writeSelection() const
{
    if ( isDefaultSelection() )
    {
        storeBootloaderGlobal();
        QFile::remove( m_selectionPath );
        return true;  // Untouched/reset page: backend absent-file no-op.
    }
    if ( !isValid() )
    {
        return false;
    }
    storeBootloaderGlobal();
    const QFileInfo info( m_selectionPath );
    QDir().mkpath( info.absolutePath() );

    QJsonObject services;
    services.insert( QStringLiteral( "bluetooth" ), m_bluetooth );
    services.insert( QStringLiteral( "timesyncd" ), m_timesyncd );
    QJsonObject appearance;
    appearance.insert( QStringLiteral( "theme" ), QStringLiteral( "hornero-signal-night" ) );
    appearance.insert( QStringLiteral( "shellPreset" ), QStringLiteral( "cockpit" ) );
    appearance.insert( QStringLiteral( "personality" ), m_personality );
    appearance.insert( QStringLiteral( "starterNest" ), m_starterNest );

    QJsonArray launchers;
    for ( const auto& item : m_selectedLaunchers )
    {
        launchers.append( item );
    }
    QJsonArray extProfiles;
    for ( const auto& item : m_selectedExtensionProfiles )
    {
        extProfiles.append( item );
    }
    QJsonArray wsProfiles;
    for ( const auto& item : m_selectedWorkstationProfiles )
    {
        wsProfiles.append( item );
    }

    QJsonObject root;
    root.insert( QStringLiteral( "edition" ), m_edition );
    root.insert( QStringLiteral( "compositor" ), m_compositor );
    root.insert( QStringLiteral( "developerCapability" ), m_developerCapability );
    root.insert( QStringLiteral( "snapshots" ), m_snapshots );
    root.insert( QStringLiteral( "extensionProfiles" ), extProfiles );
    root.insert( QStringLiteral( "workstationProfiles" ), wsProfiles );
    root.insert( QStringLiteral( "kernelProvider" ), m_kernelProvider );
    root.insert( QStringLiteral( "primaryKernel" ), m_primaryKernel );
    if ( m_fallbackKernel.isEmpty() )
    {
        root.insert( QStringLiteral( "fallbackKernel" ), QJsonValue::Null );
    }
    else
    {
        root.insert( QStringLiteral( "fallbackKernel" ), m_fallbackKernel );
    }
    root.insert( QStringLiteral( "performanceProfile" ), m_performanceProfile );
    root.insert( QStringLiteral( "bootloader" ), m_bootloader );
    root.insert( QStringLiteral( "eacMode" ), m_eacMode );
    root.insert( QStringLiteral( "firmware" ), firmware() );
    root.insert( QStringLiteral( "encryption" ), QStringLiteral( "none" ) );
    root.insert( QStringLiteral( "swap" ), m_swap );
    root.insert( QStringLiteral( "services" ), services );
    root.insert( QStringLiteral( "appearance" ), appearance );
    root.insert( QStringLiteral( "gamingLaunchers" ), launchers );
    root.insert( QStringLiteral( "proprietaryConsent" ), m_proprietaryConsent );
    root.insert( QStringLiteral( "offline" ), m_offline );
    const QByteArray payload = QJsonDocument( root ).toJson( QJsonDocument::Indented );

    const int fd = ::open( m_selectionPath.toLocal8Bit().constData(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600 );
    if ( fd < 0 )
    {
        return false;
    }
    QFile file;
    if ( !file.open( fd, QIODevice::WriteOnly, QFileDevice::AutoCloseHandle ) )
    {
        ::close( fd );
        return false;
    }
    file.setPermissions( QFileDevice::ReadOwner | QFileDevice::WriteOwner );
    return file.write( payload ) == payload.size() && file.flush();
}
