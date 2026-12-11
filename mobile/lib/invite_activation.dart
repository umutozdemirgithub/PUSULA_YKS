part of 'main.dart';

/// Accessible invitation activation view. No default passwords or invitation
/// tokens are embedded in the application; activation is server-side.
class InviteActivationPage extends StatefulWidget {
  const InviteActivationPage({
    super.key,
    required this.api,
    required this.initialEmail,
  });

  final PusulaApi api;
  final String initialEmail;

  @override
  State<InviteActivationPage> createState() => _InviteActivationPageState();
}

class _InviteActivationPageState extends State<InviteActivationPage> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _email;
  final _invitation = TextEditingController();
  final _password = TextEditingController();
  final _passwordAgain = TextEditingController();
  bool _working = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController(text: widget.initialEmail);
  }

  @override
  void dispose() {
    _email.dispose();
    _invitation.dispose();
    _password.dispose();
    _passwordAgain.dispose();
    super.dispose();
  }

  Future<void> _activate() async {
    if (_working || !(_formKey.currentState?.validate() ?? false)) return;
    setState(() { _working = true; _error = null; });
    try {
      await widget.api.activate(
        _email.text.trim(),
        _invitation.text.trim(),
        _password.text,
      );
      if (!mounted) return;
      Navigator.of(context).pop(_email.text.trim().toLowerCase());
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Davet koduyla kayıt')),
    body: SafeArea(
      child: Center(
        child: SingleChildScrollView(
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.all(20),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: Form(
              key: _formKey,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Icon(Icons.mark_email_read_outlined, color: blue, size: 54),
                  const SizedBox(height: 18),
                  const Text('Öğrenci / veli hesabını etkinleştir',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 8),
                  const Text('Koçunuzun verdiği e-posta ve tek kullanımlık davet kodunu girin. Davet kodu 72 saat geçerlidir.',
                    textAlign: TextAlign.center,
                    style: TextStyle()),
                  const SizedBox(height: 26),
                  TextFormField(
                    key: const Key('invite-email'),
                    controller: _email,
                    keyboardType: TextInputType.emailAddress,
                    autofillHints: const [AutofillHints.email],
                    autocorrect: false,
                    textCapitalization: TextCapitalization.none,
                    decoration: const InputDecoration(labelText: 'Davet edilen e-posta'),
                    validator: (v) => (v?.trim().contains('@') ?? false)
                        ? null : 'Geçerli e-posta adresini girin.',
                  ),
                  const SizedBox(height: 14),
                  TextFormField(
                    key: const Key('invite-code'),
                    controller: _invitation,
                    autocorrect: false,
                    enableSuggestions: false,
                    textCapitalization: TextCapitalization.none,
                    decoration: const InputDecoration(
                      labelText: 'Davet kodu',
                      hintText: 'Koç panelindeki kodu buraya yapıştırın',
                      prefixIcon: Icon(Icons.vpn_key_outlined),
                    ),
                    validator: (v) => (v?.trim().length ?? 0) >= 20
                        ? null : 'Geçerli davet kodunu girin.',
                  ),
                  const SizedBox(height: 14),
                  TextFormField(
                    key: const Key('invite-password'),
                    controller: _password,
                    obscureText: true,
                    autofillHints: const [AutofillHints.newPassword],
                    decoration: const InputDecoration(labelText: 'Yeni şifre (en az 12 karakter)'),
                    validator: (v) => (v?.length ?? 0) >= 12
                        ? null : 'Şifre en az 12 karakter olmalı.',
                  ),
                  const SizedBox(height: 14),
                  TextFormField(
                    key: const Key('invite-password-confirm'),
                    controller: _passwordAgain,
                    obscureText: true,
                    decoration: const InputDecoration(labelText: 'Yeni şifreyi tekrar girin'),
                    validator: (v) => v == _password.text
                        ? null : 'Şifreler birbiriyle eşleşmiyor.',
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    Text(_error!, style: const TextStyle(color: coral)),
                  ],
                  const SizedBox(height: 22),
                  FilledButton(
                    key: const Key('invite-submit'),
                    onPressed: _working ? null : _activate,
                    style: FilledButton.styleFrom(
                      minimumSize: const Size.fromHeight(52),
                      backgroundColor: blue,
                    ),
                    child: _working
                      ? const SizedBox(width: 22, height: 22,
                          child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2))
                      : const Text('Hesabı etkinleştir'),
                  ),
                  const SizedBox(height: 14),
                  TextButton(
                    onPressed: _working ? null : () => Navigator.of(context).pop(),
                    child: const Text('Giriş ekranına dön'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
