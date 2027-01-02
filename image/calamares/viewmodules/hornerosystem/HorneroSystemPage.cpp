// SPDX-License-Identifier: GPL-3.0-or-later
#include "HorneroSystemPage.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFrame>
#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QLocale>
#include <QPushButton>
#include <QScrollArea>
#include <QStandardItemModel>
#include <QToolButton>
#include <QVBoxLayout>

namespace {
QString
biText( bool spanish, const QString& en, const QString& es )
{
    return spanish ? es : en;
}

QString
editionCardDescription( const QString& edition, bool spanish )
{
    if ( edition == QStringLiteral( "studio" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "HorneroOS Studio (Supported): Wayland creative workstation with PipeWire JACK routing, realtime privileges, Ardour, Blender, Krita, Kdenlive, and OBS Studio." ),
            QStringLiteral( "HorneroOS Studio (Soportada): Estación creativa Wayland con enrutamiento PipeWire JACK, privilegios en tiempo real, Ardour, Blender, Krita, Kdenlive y OBS Studio." ) );
    }
    if ( edition == QStringLiteral( "gaming" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "HorneroOS Gaming (Supported): Flagship Wayland gaming workstation with Gamescope, GameMode, MangoHud, Vulkan ICD, and Protontricks ready. Launchers remain opt-in." ),
            QStringLiteral( "HorneroOS Gaming (Soportada): Estación gaming Wayland insignia con Gamescope, GameMode, MangoHud, Vulkan ICD y Protontricks listos. Los lanzadores requieren elección explícita." ) );
    }
    if ( edition == QStringLiteral( "server" ) || edition == QStringLiteral( "agents" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Planned headless edition in the Hornero catalogue — not yet selectable for installation." ),
            QStringLiteral( "Edición headless planificada en el catálogo Hornero — aún no seleccionable para instalación." ) );
    }
    return biText(
        spanish,
        QStringLiteral( "HorneroOS Desktop (Supported): Clean Wayland-first workstation with Hornero Shell, Control Center, layouts, and visual personalities." ),
        QStringLiteral( "HorneroOS Desktop (Soportada): Estación de trabajo Wayland limpia con Hornero Shell, Centro de Control, disposiciones y personalidades visuales." ) );
}

QString
nestSummaryText( const QString& nestId, bool spanish )
{
    if ( nestId == QStringLiteral( "cozy-desktop" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Cozy Desktop: Warm ceramic cards, Hornero Left rail, Everyday mode, recommended extensions: Calendar, Weather, Quick Notes." ),
            QStringLiteral( "Cozy Desktop: Tarjetas cálidas, barra izquierda Hornero, modo Diario, extensiones recomendadas: Calendario, Clima, Notas Rápidas." ) );
    }
    if ( nestId == QStringLiteral( "kawaii-desktop" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Kawaii Desktop: Playful lavender warmth, Bottom Dock layout, Everyday mode, recommended extensions: Capi, Emoji, Now Playing." ),
            QStringLiteral( "Kawaii Desktop: Calidez lavanda, barra inferior Dock, modo Diario, extensiones recomendadas: Capi, Emoji, Reproduciendo." ) );
    }
    if ( nestId == QStringLiteral( "professional-light" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Professional Light: Crisp Alabaster light look, Quiet personality, Focus mode, recommended extensions: Agenda, Pomodoro, World Clock." ),
            QStringLiteral( "Professional Light: Apariencia clara Alabaster, personalidad Quiet, modo Enfoque, extensiones recomendadas: Agenda, Pomodoro, Reloj Mundial." ) );
    }
    if ( nestId == QStringLiteral( "studio" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Studio Nest: Signal precision, Cockpit dual bar, Studio mode, recommended extensions: Studio Audio, Audio Deck, Equalizer, Metronome." ),
            QStringLiteral( "Studio Nest: Precisión Signal, barra dual Cockpit, modo Studio, extensiones recomendadas: Audio Studio, Audio Deck, Ecualizador, Metrónomo." ) );
    }
    if ( nestId == QStringLiteral( "gaming" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Gaming Nest: Arcade desk, Cockpit Clear overlay, Gaming mode, recommended extensions: Gaming HUD, Game Library, Bitin." ),
            QStringLiteral( "Gaming Nest: Escritorio Arcade, superposición Cockpit Clear, modo Gaming, extensiones recomendadas: Gaming HUD, Biblioteca de Juegos, Bitin." ) );
    }
    return biText(
        spanish,
        QStringLiteral( "Signal Night: Precision instrument desk, Signal personality, Cockpit dual bar, recommended extensions: System Insight, Network Scope, Git Board." ),
        QStringLiteral( "Signal Night: Escritorio de precisión, personalidad Signal, barra dual Cockpit, extensiones recomendadas: System Insight, Network Scope, Git Board." ) );
}

QString
perfSummaryText( const QString& profile, bool spanish )
{
    if ( profile == QStringLiteral( "performance" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Performance: sched-ext scx_bpfland + performance power policy on user.slice (requires sched_ext kernel; reversible to native EEVDF)." ),
            QStringLiteral( "Performance: sched-ext scx_bpfland + política de energía performance en user.slice (requiere kernel con sched_ext; reversible a EEVDF nativo)." ) );
    }
    if ( profile == QStringLiteral( "development" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Development: sched-ext scx_rusty + balanced power policy + app-agents.slice isolation for builds, containers, and AI coding agents." ),
            QStringLiteral( "Development: sched-ext scx_rusty + energía equilibrada + aislamiento app-agents.slice para compilaciones, contenedores y agentes de código." ) );
    }
    if ( profile == QStringLiteral( "studio" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Studio: sched-ext scx_lavd + performance power policy + app-studio.slice isolation for low-jitter audio and creative pipelines." ),
            QStringLiteral( "Studio: sched-ext scx_lavd + energía performance + aislamiento app-studio.slice para audio de baja latencia y flujo creativo." ) );
    }
    if ( profile == QStringLiteral( "gaming" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Gaming: sched-ext scx_lavd + performance power policy + app-games.slice for smooth frame pacing." ),
            QStringLiteral( "Gaming: sched-ext scx_lavd + energía performance + app-games.slice para estabilidad de cuadros." ) );
    }
    if ( profile == QStringLiteral( "competitive-gaming" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Competitive Gaming (EAC): sched-ext scx_flash + performance power policy + app-games.slice; pairs with linux-cachyos-eac + UEFI EAC mode." ),
            QStringLiteral( "Competitive Gaming (EAC): sched-ext scx_flash + energía performance + app-games.slice; pensado para linux-cachyos-eac + modo UEFI EAC." ) );
    }
    if ( profile == QStringLiteral( "battery" ) )
    {
        return biText(
            spanish,
            QStringLiteral( "Battery: sched-ext scx_cosmos + power-saver policy for longer laptop autonomy." ),
            QStringLiteral( "Battery: sched-ext scx_cosmos + ahorro de energía para mayor autonomía en portátiles." ) );
    }
    return biText(
        spanish,
        QStringLiteral( "Balanced (Default): Native Linux EEVDF scheduler + balanced power profile on user.slice. Zero extra scheduler daemons." ),
        QStringLiteral( "Balanced (Predeterminado): Planificador nativo Linux EEVDF + perfil equilibrado en user.slice. Sin demonios extra." ) );
}

QString
defaultPersonalityForNest( const QString& nestId )
{
    if ( nestId == QStringLiteral( "cozy-desktop" ) )
    {
        return QStringLiteral( "cozy" );
    }
    if ( nestId == QStringLiteral( "kawaii-desktop" ) )
    {
        return QStringLiteral( "kawaii" );
    }
    if ( nestId == QStringLiteral( "professional-light" ) )
    {
        return QStringLiteral( "quiet" );
    }
    if ( nestId == QStringLiteral( "gaming" ) )
    {
        return QStringLiteral( "arcade" );
    }
    return QStringLiteral( "signal" );
}
}  // namespace

HorneroSystemPage::HorneroSystemPage( HorneroSystemConfig* config, QWidget* parent )
    : QWidget( parent )
    , m_config( config )
{
    const bool es = ( QLocale::system().language() == QLocale::Spanish );

    auto* outerLayout = new QVBoxLayout( this );
    outerLayout->setContentsMargins( 0, 0, 0, 0 );

    auto* scrollArea = new QScrollArea( this );
    scrollArea->setWidgetResizable( true );
    scrollArea->setFrameShape( QFrame::NoFrame );
    auto* content = new QWidget( scrollArea );
    auto* main = new QVBoxLayout( content );
    scrollArea->setWidget( content );
    outerLayout->addWidget( scrollArea );

    auto* intro = new QLabel(
        tr( "Tailor your HorneroOS workstation. Beginner-safe defaults are already chosen; "
            "expand Advanced options below for kernels, fallback safety net, bootloader, Btrfs recovery, and EAC readiness." ) );
    intro->setWordWrap( true );
    main->addWidget( intro );

    auto* hwFrame = new QFrame();
    hwFrame->setObjectName( QStringLiteral( "hardwareBanner" ) );
    hwFrame->setFrameShape( QFrame::StyledPanel );
    auto* hwLayout = new QHBoxLayout( hwFrame );
    m_hardwareBanner = new QLabel( m_config->hardwareSummary( es ) );
    m_hardwareBanner->setWordWrap( true );
    m_applyRecommendation = new QPushButton(
        biText( es, QStringLiteral( "Apply hardware recommendation" ), QStringLiteral( "Aplicar recomendación de hardware" ) ) );
    m_applyRecommendation->setAccessibleName( tr( "Apply hardware recommendation" ) );
    m_applyRecommendation->setAccessibleDescription(
        tr( "Automatically selects recommended kernel provider, fallback kernel, and performance profile for your CPU, GPU, and firmware." ) );
    hwLayout->addWidget( m_hardwareBanner, 1 );
    hwLayout->addWidget( m_applyRecommendation );
    main->addWidget( hwFrame );

    auto* editionBox = new QGroupBox(
        biText( es, QStringLiteral( "1. Edition, capability & Wayland compositor" ),
                    QStringLiteral( "1. Edición, capacidad y compositor Wayland" ) ) );
    auto* editionLayout = new QGridLayout( editionBox );
    auto* editionLabel = new QLabel( biText( es, QStringLiteral( "Edition" ), QStringLiteral( "Edición" ) ) );
    m_edition = new QComboBox();
    m_edition->setAccessibleName( tr( "HorneroOS Edition" ) );
    m_edition->setAccessibleDescription( tr( "Select Desktop, Studio, or Gaming workstation edition. Server and Agents are planned." ) );
    for ( const auto& ed : m_config->editions() )
    {
        if ( ed == QStringLiteral( "server" ) || ed == QStringLiteral( "agents" ) )
        {
            m_edition->addItem(
                QStringLiteral( "%1 (%2)" ).arg( ed, biText( es, QStringLiteral( "Planned — unavailable" ), QStringLiteral( "Planificada — no disponible" ) ) ),
                ed );
        }
        else
        {
            m_edition->addItem(
                QStringLiteral( "%1 (%2)" ).arg( ed, biText( es, QStringLiteral( "Supported" ), QStringLiteral( "Soportada" ) ) ),
                ed );
        }
    }
    if ( auto* model = qobject_cast<QStandardItemModel*>( m_edition->model() ) )
    {
        for ( int i = 0; i < m_edition->count(); ++i )
        {
            const QString id = m_edition->itemData( i ).toString();
            if ( id == QStringLiteral( "server" ) || id == QStringLiteral( "agents" ) )
            {
                if ( auto* item = model->item( i ) )
                {
                    item->setEnabled( false );
                }
            }
        }
    }
    editionLabel->setBuddy( m_edition );
    auto* compLabel = new QLabel( biText( es, QStringLiteral( "Wayland compositor" ), QStringLiteral( "Compositor Wayland" ) ) );
    m_compositor = new QComboBox();
    m_compositor->setAccessibleName( tr( "Wayland compositor" ) );
    m_compositor->setAccessibleDescription( tr( "Choose between supported Hyprland and Niri Wayland compositors." ) );
    m_compositor->addItems( m_config->compositors() );
    compLabel->setBuddy( m_compositor );

    m_editionDescription = new QLabel();
    m_editionDescription->setWordWrap( true );
    m_developerCapability = new QCheckBox(
        biText( es,
                QStringLiteral( "Add Developer capability (base-devel, git, gdb, strace, podman, distrobox; configures development readiness)" ),
                QStringLiteral( "Agregar capacidad Developer (base-devel, git, gdb, strace, podman, distrobox; prepara entorno de desarrollo)" ) ) );
    m_developerCapability->setAccessibleName( tr( "Developer capability" ) );

    editionLayout->addWidget( editionLabel, 0, 0 );
    editionLayout->addWidget( m_edition, 0, 1 );
    editionLayout->addWidget( compLabel, 0, 2 );
    editionLayout->addWidget( m_compositor, 0, 3 );
    editionLayout->addWidget( m_editionDescription, 1, 0, 1, 4 );
    editionLayout->addWidget( m_developerCapability, 2, 0, 1, 4 );
    main->addWidget( editionBox );

    auto* nestBox = new QGroupBox(
        biText( es, QStringLiteral( "2. Visual personality & Hornero Nest starter" ),
                    QStringLiteral( "2. Personalidad visual y Hornero Nest inicial" ) ) );
    auto* nestLayout = new QGridLayout( nestBox );
    auto* personalityLabel = new QLabel( biText( es, QStringLiteral( "Visual personality" ), QStringLiteral( "Personalidad visual" ) ) );
    m_personality = new QComboBox();
    m_personality->setAccessibleName( tr( "Visual personality" ) );
    m_personality->addItems( m_config->personalities() );
    personalityLabel->setBuddy( m_personality );

    auto* nestLabel = new QLabel( biText( es, QStringLiteral( "Starter Hornero Nest" ), QStringLiteral( "Hornero Nest inicial" ) ) );
    m_starterNest = new QComboBox();
    m_starterNest->setAccessibleName( tr( "Starter Hornero Nest" ) );
    m_starterNest->addItems( m_config->starterNests() );
    nestLabel->setBuddy( m_starterNest );

    m_nestDescription = new QLabel();
    m_nestDescription->setWordWrap( true );
    nestLayout->addWidget( personalityLabel, 0, 0 );
    nestLayout->addWidget( m_personality, 0, 1 );
    nestLayout->addWidget( nestLabel, 0, 2 );
    nestLayout->addWidget( m_starterNest, 0, 3 );
    nestLayout->addWidget( m_nestDescription, 1, 0, 1, 4 );
    main->addWidget( nestBox );

    auto* perfBox = new QGroupBox(
        biText( es, QStringLiteral( "3. Performance profile (EEVDF / sched-ext SCX)" ),
                    QStringLiteral( "3. Perfil de rendimiento (EEVDF / sched-ext SCX)" ) ) );
    auto* perfLayout = new QVBoxLayout( perfBox );
    auto* perfLabel = new QLabel( tr( "Initial performance profile (runtime SCX scheduler & systemd slice isolation)" ) );
    m_perfProfile = new QComboBox();
    m_perfProfile->setAccessibleName( tr( "Performance profile" ) );
    m_perfProfile->addItems( m_config->performanceProfiles() );
    perfLabel->setBuddy( m_perfProfile );
    m_perfDescription = new QLabel();
    m_perfDescription->setWordWrap( true );
    perfLayout->addWidget( perfLabel );
    perfLayout->addWidget( m_perfProfile );
    perfLayout->addWidget( m_perfDescription );
    main->addWidget( perfBox );

    auto* bundlesBox = new QGroupBox(
        biText( es, QStringLiteral( "4. Curated app bundles, Hornero extensions & gaming launchers" ),
                    QStringLiteral( "4. Paquetes curados, extensiones Hornero y lanzadores gaming" ) ) );
    auto* bundlesLayout = new QVBoxLayout( bundlesBox );
    auto* wsNote = new QLabel(
        biText( es,
                QStringLiteral( "Optional open-source workstation bundles (Flatpak/guided apps queue cleanly for first-boot review):" ),
                QStringLiteral( "Paquetes opcionales de código abierto (apps Flatpak o guiadas se encolan para revisión en el primer inicio):" ) ) );
    wsNote->setWordWrap( true );
    bundlesLayout->addWidget( wsNote );

    auto* wsGrid = new QGridLayout();
    m_wsMinimal = new QCheckBox( QStringLiteral( "Minimal Desktop" ) );
    m_wsEveryday = new QCheckBox( QStringLiteral( "Everyday Desktop" ) );
    m_wsWorkProductivity = new QCheckBox( QStringLiteral( "Work & Productivity" ) );
    m_wsSoftwareDev = new QCheckBox( QStringLiteral( "Software Development" ) );
    m_wsAiNative = new QCheckBox( QStringLiteral( "AI-Native Workstation" ) );
    m_wsCreativeStudio = new QCheckBox( QStringLiteral( "Creative Studio" ) );
    m_wsMusicAudio = new QCheckBox( QStringLiteral( "Music & Audio Production" ) );
    m_wsGaming = new QCheckBox( QStringLiteral( "Gaming Workstation" ) );
    m_wsEducationResearch = new QCheckBox( QStringLiteral( "Education & Research" ) );
    wsGrid->addWidget( m_wsMinimal, 0, 0 );
    wsGrid->addWidget( m_wsEveryday, 0, 1 );
    wsGrid->addWidget( m_wsWorkProductivity, 0, 2 );
    wsGrid->addWidget( m_wsSoftwareDev, 1, 0 );
    wsGrid->addWidget( m_wsAiNative, 1, 1 );
    wsGrid->addWidget( m_wsCreativeStudio, 1, 2 );
    wsGrid->addWidget( m_wsMusicAudio, 2, 0 );
    wsGrid->addWidget( m_wsGaming, 2, 1 );
    wsGrid->addWidget( m_wsEducationResearch, 2, 2 );
    bundlesLayout->addLayout( wsGrid );

    auto* extNote = new QLabel(
        biText( es,
                QStringLiteral( "Official Hornero extension composition (all extensions remain disabled until you review & trust them in First Flight / Control Center):" ),
                QStringLiteral( "Composición oficial de extensiones Hornero (permanecen desactivadas hasta que las apruebes en Primer Vuelo / Centro de Control):" ) ) );
    extNote->setWordWrap( true );
    bundlesLayout->addWidget( extNote );
    auto* extRow = new QHBoxLayout();
    m_extBase = new QCheckBox( QStringLiteral( "Base Graphical" ) );
    m_extBase->setChecked( true );
    m_extDeveloper = new QCheckBox( QStringLiteral( "Developer" ) );
    m_extStudio = new QCheckBox( QStringLiteral( "Studio" ) );
    m_extGaming = new QCheckBox( QStringLiteral( "Gaming" ) );
    m_extOptional = new QCheckBox( QStringLiteral( "Optional" ) );
    extRow->addWidget( m_extBase );
    extRow->addWidget( m_extDeveloper );
    extRow->addWidget( m_extStudio );
    extRow->addWidget( m_extGaming );
    extRow->addWidget( m_extOptional );
    bundlesLayout->addLayout( extRow );

    m_steam = new QCheckBox( tr( "Steam (proprietary client; requires EULA consent; Proton managed by Steam)" ) );
    m_lutris = new QCheckBox( tr( "Lutris (open-source multi-launcher)" ) );
    m_heroic = new QCheckBox( tr( "Heroic Games Launcher (open-source; queued via Flatpak on first boot)" ) );
    m_epic = new QCheckBox( tr( "Epic Games Launcher / Fortnite readiness (proprietary; queued guided setup on first boot)" ) );
    m_proprietaryConsent = new QCheckBox(
        tr( "I accept the vendor Terms of Service / EULA for selected proprietary launchers" ) );
    bundlesLayout->addWidget( m_steam );
    bundlesLayout->addWidget( m_lutris );
    bundlesLayout->addWidget( m_heroic );
    bundlesLayout->addWidget( m_epic );
    bundlesLayout->addWidget( m_proprietaryConsent );
    main->addWidget( bundlesBox );

    m_advancedToggle = new QToolButton();
    m_advancedToggle->setObjectName( QStringLiteral( "advancedToggle" ) );
    m_advancedToggle->setCheckable( true );
    m_advancedToggle->setChecked( false );
    m_advancedToggle->setToolButtonStyle( Qt::ToolButtonTextBesideIcon );
    m_advancedToggle->setArrowType( Qt::RightArrow );
    m_advancedToggle->setText(
        biText( es,
                QStringLiteral( "Show advanced kernel, bootloader, Btrfs recovery, LUKS2 & EAC security options" ),
                QStringLiteral( "Mostrar opciones avanzadas de kernel, gestor de arranque, recuperación Btrfs, LUKS2 y seguridad EAC" ) ) );
    m_advancedToggle->setAccessibleName( tr( "Toggle advanced system options" ) );
    main->addWidget( m_advancedToggle );

    m_advancedPanel = new QWidget();
    m_advancedPanel->setVisible( false );
    auto* advLayout = new QVBoxLayout( m_advancedPanel );
    advLayout->setContentsMargins( 0, 0, 0, 0 );

    auto* kernelBox = new QGroupBox( tr( "Kernel provider, primary and fallback safety net" ) );
    auto* kernelLayout = new QVBoxLayout( kernelBox );
    m_provider = new QComboBox();
    m_provider->setAccessibleName( tr( "Kernel provider" ) );
    m_provider->addItems( m_config->kernelProviders() );
    m_primary = new QComboBox();
    m_primary->setAccessibleName( tr( "Primary kernel" ) );
    m_primary->addItems( m_config->kernels() );
    m_fallback = new QComboBox();
    m_fallback->setAccessibleName( tr( "Fallback kernel" ) );
    m_fallback->addItem( tr( "None" ), QString() );
    for ( const auto& kernel : m_config->kernels() )
    {
        m_fallback->addItem( kernel, kernel );
    }
    auto* provLabel = new QLabel( tr( "Kernel provider (Arch official default; CachyOS Level 1 opt-in keeps SigLevel intact)" ) );
    provLabel->setBuddy( m_provider );
    auto* primLabel = new QLabel( tr( "Primary kernel" ) );
    primLabel->setBuddy( m_primary );
    auto* fallLabel = new QLabel( tr( "Fallback kernel (recommended safety net: linux-lts or linux; adds headers)" ) );
    fallLabel->setBuddy( m_fallback );
    kernelLayout->addWidget( provLabel );
    kernelLayout->addWidget( m_provider );
    kernelLayout->addWidget( primLabel );
    kernelLayout->addWidget( m_primary );
    kernelLayout->addWidget( fallLabel );
    kernelLayout->addWidget( m_fallback );
    advLayout->addWidget( kernelBox );

    auto* bootBox = new QGroupBox( tr( "Bootloader, Btrfs snapshots, LUKS2, Secure Boot / EAC & services" ) );
    auto* bootLayout = new QVBoxLayout( bootBox );
    m_bootloader = new QComboBox();
    m_bootloader->setAccessibleName( tr( "Bootloader" ) );
    m_bootloader->addItem( QStringLiteral( "grub" ) );
    m_bootloader->addItem( QStringLiteral( "systemd-boot" ) );

    m_snapshots = new QCheckBox(
        biText( es,
                QStringLiteral( "Enable Btrfs Snapper recovery readiness (/@snapshots + boot-trial safety net on Btrfs targets)" ),
                QStringLiteral( "Habilitar preparación de recuperación Btrfs Snapper (/@snapshots + prueba de arranque segura en Btrfs)" ) ) );
    m_snapshots->setAccessibleName( tr( "Btrfs Snapper recovery readiness" ) );

    auto* storageGuidance = new QLabel(
        biText( es,
                QStringLiteral( "Storage & Dual-Boot guidance: Default partitioning uses Btrfs with /@snapshots and supports LUKS2 encryption (configured on the Partition step). Existing Windows Boot Manager & EFI partitions are preserved." ),
                QStringLiteral( "Guía de almacenamiento y arranque dual: El particionado usa Btrfs con /@snapshots y soporta cifrado LUKS2 (en el paso Particiones). Windows Boot Manager y las particiones EFI existentes se preservan." ) ) );
    storageGuidance->setWordWrap( true );

    m_eacMode = new QCheckBox(
        tr( "Competitive Gaming / EAC Linux v2 readiness (UEFI only; isolated signed systemd-boot entry, "
            "preserves GRUB/Windows/Microsoft keys, never silently modifies firmware keys, never chainloads GRUB or auto-signs with sbctl)" ) );
    const bool isUefi = m_config->firmware() == QStringLiteral( "uefi" );
    m_eacMode->setEnabled( isUefi );

    m_swap = new QComboBox();
    m_swap->setAccessibleName( tr( "Swap configuration" ) );
    m_swap->addItem( QStringLiteral( "none" ) );
    m_swap->addItem( QStringLiteral( "file" ) );
    m_swap->addItem( tr( "partition (only without LUKS; no hibernation)" ), QStringLiteral( "partition" ) );

    m_bluetooth = new QCheckBox( tr( "Bluetooth service" ) );
    m_bluetooth->setChecked( true );
    m_timesyncd = new QCheckBox( tr( "Time synchronisation (systemd-timesyncd)" ) );
    m_timesyncd->setChecked( true );
    m_offline = new QCheckBox(
        tr( "Offline installation (default Arch linux kernel only; Flatpak/guided apps queue for first boot)" ) );

    auto* bootLabel = new QLabel( tr( "Bootloader" ) );
    bootLabel->setBuddy( m_bootloader );
    auto* swapLabel = new QLabel( tr( "Swap" ) );
    swapLabel->setBuddy( m_swap );

    bootLayout->addWidget( bootLabel );
    bootLayout->addWidget( m_bootloader );
    bootLayout->addWidget( m_snapshots );
    bootLayout->addWidget( storageGuidance );
    bootLayout->addWidget( m_eacMode );
    bootLayout->addWidget( swapLabel );
    bootLayout->addWidget( m_swap );
    bootLayout->addWidget( m_bluetooth );
    bootLayout->addWidget( m_timesyncd );
    bootLayout->addWidget( m_offline );
    advLayout->addWidget( bootBox );
    main->addWidget( m_advancedPanel );

    m_note = new QLabel();
    m_note->setObjectName( QStringLiteral( "noteLabel" ) );
    m_note->setWordWrap( true );
    main->addWidget( m_note );
    m_error = new QLabel();
    m_error->setObjectName( QStringLiteral( "errorLabel" ) );
    m_error->setWordWrap( true );
    main->addWidget( m_error );
    main->addStretch();

    connect( m_advancedToggle, &QToolButton::toggled, this, [ this ]( bool checked ) {
        m_advancedPanel->setVisible( checked );
        m_advancedToggle->setArrowType( checked ? Qt::DownArrow : Qt::RightArrow );
    } );

    connect( m_starterNest, &QComboBox::currentTextChanged, this, [ this ]( const QString& nest ) {
        const QString targetPersonality = defaultPersonalityForNest( nest );
        if ( m_personality->currentText() != targetPersonality )
        {
            m_personality->setCurrentText( targetPersonality );
        }
    } );

    connect( m_applyRecommendation, &QPushButton::clicked, this, [ this ]() {
        const QString edition = m_edition->currentData().toString();
        const QString recProv = m_config->recommendedKernelProviderForEdition( edition );
        const QString recKernel = m_config->recommendedPrimaryKernelForEdition( edition );
        const QString recFall = m_config->recommendedFallbackKernel();
        const QString recPerf = m_config->recommendedPerformanceProfileForEdition( edition );
        m_provider->setCurrentText( recProv );
        m_primary->setCurrentText( recKernel );
        const int fallIdx = m_fallback->findData( recFall );
        if ( fallIdx >= 0 )
        {
            m_fallback->setCurrentIndex( fallIdx );
        }
        m_perfProfile->setCurrentText( recPerf );
    } );

    auto onChange = [ this, es ]() {
        if ( m_eacMode->isChecked() )
        {
            if ( m_provider->currentText() != QStringLiteral( "cachyos" ) )
            {
                m_provider->setCurrentText( QStringLiteral( "cachyos" ) );
            }
            if ( m_primary->currentText() != QStringLiteral( "linux-cachyos-eac" )
                 && m_fallback->currentData().toString() != QStringLiteral( "linux-cachyos-eac" ) )
            {
                m_primary->setCurrentText( QStringLiteral( "linux-cachyos-eac" ) );
            }
        }
        syncToConfig();
        m_editionDescription->setText( editionCardDescription( m_config->edition(), es ) );
        m_nestDescription->setText( nestSummaryText( m_config->starterNest(), es ) );
        m_perfDescription->setText( perfSummaryText( m_perfProfile->currentText(), es ) );
        m_error->setText( m_config->errorString() );
        m_error->setVisible( !m_error->text().isEmpty() );

        if ( m_eacMode->isChecked() )
        {
            m_note->setText(
                tr( "EAC mode provisions an isolated UEFI entry at /boot/EFI/hornero-eac/systemd-bootx64.efi "
                    "without re-signing upstream artifacts or replacing GRUB/Windows. Recommended ESP: at least %1 MiB." )
                    .arg( m_config->espMiB() ) );
        }
        else if ( m_offline->isChecked() )
        {
            m_note->setText(
                tr( "Offline installation installs only the local Arch 'linux' kernel and offline repository packages. "
                    "Selected Flatpak/guided apps are queued in ~/.config/hornero/store-onboarding-queue.json for your first online boot." ) );
        }
        else if ( m_bootloader->currentText() == QStringLiteral( "systemd-boot" ) )
        {
            m_note->setText(
                tr( "systemd-boot needs UEFI and an EFI system partition of at "
                    "least %1 MiB; size it on the Partition page. A swap "
                    "partition is aborted if you enable LUKS there." )
                    .arg( m_config->espMiB() ) );
        }
        else
        {
            m_note->setText(
                tr( "Recommended ESP: %1 MiB. A swap partition is aborted if you enable LUKS on the "
                    "Partition page. Hibernation is not offered." )
                    .arg( m_config->espMiB() ) );
        }
        Q_EMIT changed();
    };

    connect( m_edition, &QComboBox::currentTextChanged, this, onChange );
    connect( m_compositor, &QComboBox::currentTextChanged, this, onChange );
    connect( m_developerCapability, &QCheckBox::toggled, this, onChange );
    connect( m_personality, &QComboBox::currentTextChanged, this, onChange );
    connect( m_starterNest, &QComboBox::currentTextChanged, this, onChange );
    connect( m_perfProfile, &QComboBox::currentTextChanged, this, onChange );
    connect( m_wsMinimal, &QCheckBox::toggled, this, onChange );
    connect( m_wsEveryday, &QCheckBox::toggled, this, onChange );
    connect( m_wsWorkProductivity, &QCheckBox::toggled, this, onChange );
    connect( m_wsSoftwareDev, &QCheckBox::toggled, this, onChange );
    connect( m_wsAiNative, &QCheckBox::toggled, this, onChange );
    connect( m_wsCreativeStudio, &QCheckBox::toggled, this, onChange );
    connect( m_wsMusicAudio, &QCheckBox::toggled, this, onChange );
    connect( m_wsGaming, &QCheckBox::toggled, this, onChange );
    connect( m_wsEducationResearch, &QCheckBox::toggled, this, onChange );
    connect( m_extBase, &QCheckBox::toggled, this, onChange );
    connect( m_extDeveloper, &QCheckBox::toggled, this, onChange );
    connect( m_extStudio, &QCheckBox::toggled, this, onChange );
    connect( m_extGaming, &QCheckBox::toggled, this, onChange );
    connect( m_extOptional, &QCheckBox::toggled, this, onChange );
    connect( m_provider, &QComboBox::currentTextChanged, this, onChange );
    connect( m_primary, &QComboBox::currentTextChanged, this, onChange );
    connect( m_fallback, &QComboBox::currentTextChanged, this, onChange );
    connect( m_bootloader, &QComboBox::currentTextChanged, this, onChange );
    connect( m_snapshots, &QCheckBox::toggled, this, onChange );
    connect( m_eacMode, &QCheckBox::toggled, this, onChange );
    connect( m_swap, &QComboBox::currentTextChanged, this, onChange );
    connect( m_bluetooth, &QCheckBox::toggled, this, onChange );
    connect( m_timesyncd, &QCheckBox::toggled, this, onChange );
    connect( m_offline, &QCheckBox::toggled, this, onChange );
    connect( m_steam, &QCheckBox::toggled, this, onChange );
    connect( m_lutris, &QCheckBox::toggled, this, onChange );
    connect( m_heroic, &QCheckBox::toggled, this, onChange );
    connect( m_epic, &QCheckBox::toggled, this, onChange );
    connect( m_proprietaryConsent, &QCheckBox::toggled, this, onChange );
    onChange();
}

void
HorneroSystemPage::syncToConfig()
{
    const QString ed = m_edition->currentData().toString();
    m_config->setEdition( ed.isEmpty() ? m_edition->currentText() : ed );
    m_config->setCompositor( m_compositor->currentText() );
    m_config->setDeveloperCapability( m_developerCapability->isChecked() );
    m_config->setPersonality( m_personality->currentText() );
    m_config->setStarterNest( m_starterNest->currentText() );

    QStringList ws;
    if ( m_wsMinimal->isChecked() ) ws << QStringLiteral( "minimal" );
    if ( m_wsEveryday->isChecked() ) ws << QStringLiteral( "everyday-desktop" );
    if ( m_wsWorkProductivity->isChecked() ) ws << QStringLiteral( "work-productivity" );
    if ( m_wsSoftwareDev->isChecked() ) ws << QStringLiteral( "software-development" );
    if ( m_wsAiNative->isChecked() ) ws << QStringLiteral( "ai-native-workstation" );
    if ( m_wsCreativeStudio->isChecked() ) ws << QStringLiteral( "creative-studio" );
    if ( m_wsMusicAudio->isChecked() ) ws << QStringLiteral( "music-audio-production" );
    if ( m_wsGaming->isChecked() ) ws << QStringLiteral( "gaming" );
    if ( m_wsEducationResearch->isChecked() ) ws << QStringLiteral( "education-research" );
    m_config->setSelectedWorkstationProfiles( ws );

    QStringList ext;
    if ( m_extBase->isChecked() ) ext << QStringLiteral( "base-graphical" );
    if ( m_extDeveloper->isChecked() ) ext << QStringLiteral( "developer" );
    if ( m_extStudio->isChecked() ) ext << QStringLiteral( "studio" );
    if ( m_extGaming->isChecked() ) ext << QStringLiteral( "gaming" );
    if ( m_extOptional->isChecked() ) ext << QStringLiteral( "optional" );
    m_config->setSelectedExtensionProfiles( ext );

    m_config->setKernelProvider( m_provider->currentText() );
    m_config->setPrimaryKernel( m_primary->currentText() );
    m_config->setFallbackKernel( m_fallback->currentData().toString() );
    m_config->setPerformanceProfile( m_perfProfile->currentText() );
    m_config->setBootloader( m_bootloader->currentText() );
    m_config->setSnapshots( m_snapshots->isChecked() );
    m_config->setEacMode( m_eacMode->isChecked() ? QStringLiteral( "eac-ready" )
                                                 : QStringLiteral( "standard" ) );
    const QString swap = m_swap->currentData().toString();
    m_config->setSwap( swap.isEmpty() ? m_swap->currentText() : swap );
    m_config->setBluetooth( m_bluetooth->isChecked() );
    m_config->setTimesyncd( m_timesyncd->isChecked() );
    QStringList launchers;
    if ( m_steam->isChecked() )
    {
        launchers << QStringLiteral( "steam" );
    }
    if ( m_lutris->isChecked() )
    {
        launchers << QStringLiteral( "lutris" );
    }
    if ( m_heroic->isChecked() )
    {
        launchers << QStringLiteral( "heroic-games-launcher" );
    }
    if ( m_epic->isChecked() )
    {
        launchers << QStringLiteral( "epic-games-launcher" );
    }
    m_config->setSelectedLaunchers( launchers );
    m_config->setProprietaryConsent( m_proprietaryConsent->isChecked() );
    m_config->setOffline( m_offline->isChecked() );
}
