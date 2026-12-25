# NjordDeployEditor.spec
import platform

# Placeholders to prevent PyCharm unresolved reference warnings at design time
if "Analysis" not in globals():
    # noinspection PyUnusedLocal
    class Analysis:
        def __init__(self, *args, **kwargs):
            self.pure = None
            self.zipped_data = None
            self.scripts = None
            self.binaries = None
            self.zipfiles = None
            self.datas = None

if "PYZ" not in globals():
    # noinspection PyUnusedLocal
    class PYZ:
        def __init__(self, *args, **kwargs):
            pass

if "EXE" not in globals():
    # noinspection PyUnusedLocal
    class EXE:
        def __init__(self, *args, **kwargs):
            pass


icon_file = None
if platform.system() == "Windows":
    icon_file = "images/favicon.ico"
elif platform.system() == "Darwin":
    icon_file = "images/njorddeploy-apple.icns"

from PyInstaller.utils.hooks import collect_data_files

stripe_datas = []
try:
    stripe_datas = collect_data_files('stripe') + collect_data_files('certifi')
except Exception:
    pass

a = Analysis(
    ['run_editor.py'],
    pathex=['src'],
    binaries=[],
    datas=[
        ('src/editor_app/templates', 'src/editor_app/templates'),
        ('src/editor_app/templates', 'templates'),
        ('src/editor_app/static', 'src/editor_app/static'),
        ('src/editor_app/static', 'static'),
        ('src/configurator_app/static/css', 'src/configurator_app/static/css'),
        ('config', 'config'),
        ('component_templates', 'component_templates'),
        ('src/locales', 'src/locales'),
        ('src/locales', 'locales'),
        ('README.md', '.'),
    ] + stripe_datas,
    hiddenimports=[
        'waitress',
        'nacl',
        'bcrypt',
        'cryptography',
        'editor_app',
        'editor_app.app',
        'editor_app.routes',
        'editor_app.routes.ai_generate_routes',
        'editor_app.routes.ai_save_routes',
        'editor_app.routes.auth_routes',
        'editor_app.routes.catalog_admin_routes',
        'editor_app.routes.component_routes',
        'editor_app.routes.context',
        'editor_app.routes.sync_git_routes',
        'src.editor_app',
        'src.editor_app.app',
        'src.editor_app.routes',
        'src.editor_app.routes.ai_generate_routes',
        'src.editor_app.routes.ai_save_routes',
        'src.editor_app.routes.auth_routes',
        'src.editor_app.routes.catalog_admin_routes',
        'src.editor_app.routes.component_routes',
        'src.editor_app.routes.context',
        'src.editor_app.routes.sync_git_routes',
        'configurator_app',
        'configurator_app.app',
        'src.configurator_app',
        'src.configurator_app.app',
        'stripe',
        'managers',
        'managers.agent_manager',
        'managers.artifact_generator',
        'managers.backup_manager',
        'managers.billing_manager',
        'managers.component_manager',
        'managers.component_reader',
        'managers.component_renderer',
        'managers.component_writer',
        'managers.database_manager',
        'managers.deployment_evaluator',
        'managers.deployment_manager',
        'managers.setup_manager',
        'managers.ssh_manager',
        'managers.sync_manager',
        'src.managers',
        'src.managers.agent_manager',
        'src.managers.artifact_generator',
        'src.managers.backup_manager',
        'src.managers.billing_manager',
        'src.managers.component_manager',
        'src.managers.component_reader',
        'src.managers.component_renderer',
        'src.managers.component_writer',
        'src.managers.database_manager',
        'src.managers.deployment_evaluator',
        'src.managers.deployment_manager',
        'src.managers.setup_manager',
        'src.managers.ssh_manager',
        'src.managers.sync_manager',
        'management_tools',
        'management_tools.logic',
        'management_tools.routes',
        'src.management_tools',
        'src.management_tools.logic',
        'src.management_tools.routes',
        'utils',
        'utils.ai_failure_diagnoser',
        'utils.ai_generator',
        'utils.ai_generator_engine',
        'utils.ai_provider_manager',
        'utils.auth_utils',
        'utils.container_engine',
        'utils.dashy_updater',
        'utils.failed_components',
        'utils.frigate_camera_config_tool',
        'utils.fums_notifier',
        'utils.generation_logger',
        'utils.i18n',
        'utils.proxmox_client',
        'utils.resource_utils',
        'utils.risa_prefilter',
        'utils.screenshot_utils',
        'utils.security_utils',
        'utils.ssh_utils',
        'utils.template_header',
        'utils.wake_on_lan',
        'src.utils',
        'src.utils.ai_failure_diagnoser',
        'src.utils.ai_generator',
        'src.utils.ai_generator_engine',
        'src.utils.ai_provider_manager',
        'src.utils.auth_utils',
        'src.utils.container_engine',
        'src.utils.dashy_updater',
        'src.utils.failed_components',
        'src.utils.frigate_camera_config_tool',
        'src.utils.fums_notifier',
        'src.utils.generation_logger',
        'src.utils.i18n',
        'src.utils.proxmox_client',
        'src.utils.resource_utils',
        'src.utils.risa_prefilter',
        'src.utils.screenshot_utils',
        'src.utils.security_utils',
        'src.utils.ssh_utils',
        'src.utils.template_header',
        'src.utils.wake_on_lan',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name='NjordDeployEditor',
    debug=False,
    strip=False,
    upx=False,
    console=True,
    icon=icon_file
)
