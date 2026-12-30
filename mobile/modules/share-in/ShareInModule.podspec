require 'json'

package = JSON.parse(File.read(File.join(__dir__, 'package.json')))

Pod::Spec.new do |s|
  s.name           = 'ShareInModule'
  s.version        = package['version']
  s.summary        = 'My Trade Portal share-in handoff module'
  s.description    = 'Expo Module that reads shared items from the iOS App Group container.'
  s.license        = 'MIT'
  s.author         = 'My Trade Portal'
  s.homepage       = 'https://mytradeportal.co.uk'
  s.platform       = :ios, '15.0'
  s.source         = { git: 'https://mytradeportal.co.uk' }
  s.static_framework = true

  s.dependency 'ExpoModulesCore'

  s.pod_target_xcconfig = {
    'DEFINES_MODULE' => 'YES',
    'SWIFT_COMPILATION_MODE' => 'wholemodule'
  }

  s.source_files = "**/*.{h,m,swift}"
end
